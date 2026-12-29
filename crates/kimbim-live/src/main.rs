// SPDX-License-Identifier: GPL-3.0-or-later
//! Development relay for live protocol v0. Not a production auth service.

use std::collections::HashMap;
use std::fs;
use std::net::SocketAddr;
use std::sync::Arc;
use std::time::Duration;

use axum::extract::State;
use axum::extract::ws::{Message, WebSocket, WebSocketUpgrade};
use axum::http::{
    HeaderMap, HeaderValue, StatusCode,
    header::{AUTHORIZATION, WWW_AUTHENTICATE},
};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use axum_server::tls_rustls::RustlsConfig;
use serde::{Deserialize, Serialize};
use serde_json::json;
use tokio::sync::{Mutex, broadcast};

use kimbim_live::protocol::{
    ClientEnvelope, ClientMessage, PROTOCOL_VERSION, ServerMessage, SessionInfo, server,
};
use kimbim_live::session::LiveError;
use kimbim_live::{DEFAULT_MAX_OP_BYTES, DEFAULT_MAX_PEERS, DEFAULT_MAX_REPLAY, Hub};

const HELLO_TIMEOUT: Duration = Duration::from_secs(10);
const BROADCAST_CAPACITY: usize = 1024;

#[derive(Clone)]
struct AppState {
    hub: Arc<Hub>,
    rooms: Arc<Mutex<HashMap<String, broadcast::Sender<ServerMessage>>>>,
    token: Arc<String>,
}

impl AppState {
    async fn room(&self, session: &str) -> broadcast::Sender<ServerMessage> {
        let mut rooms = self.rooms.lock().await;
        rooms
            .entry(session.to_owned())
            .or_insert_with(|| broadcast::channel(BROADCAST_CAPACITY).0)
            .clone()
    }

    async fn drop_room(&self, session: &str) {
        self.rooms.lock().await.remove(session);
    }
}

#[derive(Debug, Deserialize)]
struct CreateSessionRequest {
    project: String,
    option: String,
    base_commit: String,
    #[serde(default)]
    mode: String,
}

#[derive(Debug, Serialize)]
struct CreateSessionResponse {
    session: String,
    join_token: String,
}

#[derive(Debug)]
struct ApiError {
    status: StatusCode,
    code: &'static str,
    message: String,
}

impl ApiError {
    fn unauthorized() -> Self {
        Self {
            status: StatusCode::UNAUTHORIZED,
            code: "bad_token",
            message: "missing or invalid token".into(),
        }
    }

    fn bad_request(message: impl Into<String>) -> Self {
        Self {
            status: StatusCode::BAD_REQUEST,
            code: "bad_envelope",
            message: message.into(),
        }
    }
}

impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        let unauthorized = self.status == StatusCode::UNAUTHORIZED;
        let mut response = (
            self.status,
            Json(json!({
                "ok": false,
                "error": { "code": self.code, "message": self.message }
            })),
        )
            .into_response();
        if unauthorized {
            response
                .headers_mut()
                .insert(WWW_AUTHENTICATE, HeaderValue::from_static("Bearer"));
        }
        response
    }
}

#[tokio::main]
async fn main() {
    let token = read_token();
    if token.trim().is_empty() {
        eprintln!("set LIVE_TOKEN (or LIVE_DEV_TOKEN, or LIVE_TOKEN_FILE) before starting kimbim-live");
        std::process::exit(2);
    }
    if token.len() < 16 {
        eprintln!("warning: the live token is shorter than 16 characters");
    }

    let max_replay = env_usize("LIVE_MAX_REPLAY", DEFAULT_MAX_REPLAY);
    let max_op_bytes = env_usize("LIVE_MAX_OP_BYTES", DEFAULT_MAX_OP_BYTES);
    let max_peers = env_usize("LIVE_MAX_PEERS", DEFAULT_MAX_PEERS);
    let addr: SocketAddr = std::env::var("LIVE_ADDR")
        .unwrap_or_else(|_| "127.0.0.1:8095".into())
        .parse()
        .unwrap_or_else(|err| {
            eprintln!("LIVE_ADDR is not a socket address: {err}");
            std::process::exit(2);
        });

    let state = AppState {
        hub: Arc::new(Hub::new(max_replay, max_op_bytes, max_peers)),
        rooms: Arc::new(Mutex::new(HashMap::new())),
        token: Arc::new(token),
    };

    let app = Router::new()
        .route("/health", get(health))
        .route("/sessions", post(create_session))
        .route("/ws", get(ws))
        .with_state(state);

    let cert = std::env::var("LIVE_TLS_CERT").ok();
    let key = std::env::var("LIVE_TLS_KEY").ok();
    match (cert, key) {
        (Some(cert), Some(key)) => {
            let config = RustlsConfig::from_pem_file(cert, key)
                .await
                .unwrap_or_else(|err| {
                    eprintln!("cannot load the TLS certificate and key: {err}");
                    std::process::exit(2);
                });
            println!("kimbim-live listening on https://{addr}");
            if let Err(err) = axum_server::bind_rustls(addr, config)
                .serve(app.into_make_service())
                .await
            {
                eprintln!("server stopped: {err}");
                std::process::exit(1);
            }
        }
        (None, None) => {
            if !addr.ip().is_loopback() {
                eprintln!(
                    "warning: serving plain HTTP on {addr}; set LIVE_TLS_CERT and LIVE_TLS_KEY \
                     for a non-loopback deployment"
                );
            }
            let listener = match tokio::net::TcpListener::bind(addr).await {
                Ok(listener) => listener,
                Err(err) => {
                    eprintln!("cannot bind {addr}: {err}");
                    std::process::exit(1);
                }
            };
            println!("kimbim-live listening on http://{addr}");
            if let Err(err) = axum::serve(listener, app.into_make_service()).await {
                eprintln!("server stopped: {err}");
                std::process::exit(1);
            }
        }
        _ => {
            eprintln!("set both LIVE_TLS_CERT and LIVE_TLS_KEY, or neither");
            std::process::exit(2);
        }
    }
}

fn env_usize(name: &str, default: usize) -> usize {
    match std::env::var(name) {
        Ok(value) if !value.trim().is_empty() => value.parse().unwrap_or_else(|err| {
            eprintln!("{name} is not a positive integer: {err}");
            std::process::exit(2);
        }),
        _ => default,
    }
}

async fn health() -> Json<serde_json::Value> {
    Json(json!({
        "ok": true,
        "service": "kimbim-live",
        "version": env!("CARGO_PKG_VERSION")
    }))
}

fn read_token() -> String {
    if let Ok(path) = std::env::var("LIVE_TOKEN_FILE") {
        return match fs::read_to_string(&path) {
            Ok(text) => text.trim().to_owned(),
            Err(err) => {
                eprintln!("cannot read LIVE_TOKEN_FILE {path}: {err}");
                std::process::exit(2);
            }
        };
    }
    std::env::var("LIVE_TOKEN")
        .or_else(|_| std::env::var("LIVE_DEV_TOKEN"))
        .unwrap_or_default()
}

fn constant_time_eq(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    let mut diff = 0u8;
    for (x, y) in a.iter().zip(b) {
        diff |= x ^ y;
    }
    diff == 0
}

fn authorized(headers: &HeaderMap, token: &str) -> bool {
    headers
        .get(AUTHORIZATION)
        .and_then(|value| value.to_str().ok())
        .and_then(|value| value.strip_prefix("Bearer "))
        .is_some_and(|value| constant_time_eq(value.as_bytes(), token.as_bytes()))
}

async fn create_session(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(body): Json<CreateSessionRequest>,
) -> Result<Json<CreateSessionResponse>, ApiError> {
    if !authorized(&headers, &state.token) {
        return Err(ApiError::unauthorized());
    }
    if body.project.trim().is_empty() {
        return Err(ApiError::bad_request("project is empty"));
    }
    if body.option.trim().is_empty() {
        return Err(ApiError::bad_request("option is empty"));
    }
    if body.base_commit.trim().is_empty() {
        return Err(ApiError::bad_request("base_commit is empty"));
    }
    let mode = if body.mode.trim().is_empty() {
        "auto".to_owned()
    } else {
        body.mode.trim().to_lowercase()
    };
    if mode != "auto" && mode != "manual" {
        return Err(ApiError::bad_request("mode must be auto or manual"));
    }

    let info = SessionInfo {
        project: body.project.trim().to_owned(),
        option: body.option.trim().to_owned(),
        base_commit: body.base_commit.trim().to_owned(),
        mode,
    };
    let (session, join_token) = state.hub.create(info);
    Ok(Json(CreateSessionResponse {
        session,
        join_token,
    }))
}

async fn ws(State(state): State<AppState>, ws: WebSocketUpgrade) -> impl IntoResponse {
    ws.on_upgrade(move |socket| run_socket(socket, state))
}

async fn run_socket(mut socket: WebSocket, state: AppState) {
    let first = match tokio::time::timeout(HELLO_TIMEOUT, socket.recv()).await {
        Ok(Some(Ok(Message::Text(text)))) => text,
        Ok(Some(Ok(Message::Close(_)))) | Ok(None) => return,
        Ok(Some(Ok(_))) => {
            let _ = send_error(
                &mut socket,
                "hello_required",
                "send a hello text frame first",
            )
            .await;
            return;
        }
        Ok(Some(Err(_))) => return,
        Err(_) => {
            let _ = send_error(&mut socket, "hello_required", "hello timed out").await;
            return;
        }
    };

    let envelope: ClientEnvelope = match serde_json::from_str(first.as_str()) {
        Ok(envelope) => envelope,
        Err(err) => {
            let _ = send_error(&mut socket, "bad_envelope", format!("invalid hello: {err}")).await;
            return;
        }
    };
    if envelope.v != PROTOCOL_VERSION {
        let _ = send_error(&mut socket, "bad_envelope", "unsupported protocol version").await;
        return;
    }
    let ClientMessage::Hello {
        session,
        token,
        peer,
        last_seq,
    } = envelope.message
    else {
        let _ = send_error(&mut socket, "hello_required", "send hello first").await;
        return;
    };

    let welcome = match state.hub.join(&session, &token, &peer, last_seq) {
        Ok(welcome) => welcome,
        Err(err) => {
            let _ = send_error(&mut socket, live_code(&err), err.to_string()).await;
            return;
        }
    };

    let tx = state.room(&session).await;
    let _ = tx.send(ServerMessage::PeerJoined { peer: peer.clone() });
    let mut rx = tx.subscribe();

    if send_message(&mut socket, welcome).await.is_err() {
        state.hub.leave(&session, &peer);
        return;
    }

    loop {
        tokio::select! {
            incoming = socket.recv() => {
                match incoming {
                    Some(Ok(Message::Text(text))) => {
                        if handle_client_text(&state, &session, &peer, &tx, &mut socket, text.as_str()).await.is_err() {
                            break;
                        }
                    }
                    Some(Ok(Message::Close(_))) | None => break,
                    Some(Ok(Message::Ping(_) | Message::Pong(_))) => {}
                    Some(Ok(Message::Binary(_))) => {
                        let _ = send_error(&mut socket, "bad_envelope", "binary frames are not used").await;
                        break;
                    }
                    Some(Err(_)) => break,
                }
            }
            broadcast = rx.recv() => {
                match broadcast {
                    Ok(message) => {
                        if send_message(&mut socket, message).await.is_err() {
                            break;
                        }
                    }
                    Err(broadcast::error::RecvError::Lagged(_)) => {
                        let _ = send_error(&mut socket, "lagged", "reconnect and replay from last_seq").await;
                        break;
                    }
                    Err(broadcast::error::RecvError::Closed) => break,
                }
            }
        }
    }

    state.hub.leave(&session, &peer);
    let _ = tx.send(ServerMessage::PeerLeft { peer });
    if state.hub.remove_if_empty(&session) {
        state.drop_room(&session).await;
    }
}

async fn handle_client_text(
    state: &AppState,
    session: &str,
    peer: &str,
    tx: &broadcast::Sender<ServerMessage>,
    socket: &mut WebSocket,
    text: &str,
) -> Result<(), ()> {
    let envelope: ClientEnvelope = match serde_json::from_str(text) {
        Ok(envelope) => envelope,
        Err(err) => {
            send_error(socket, "bad_envelope", format!("invalid message: {err}"))
                .await
                .map_err(|_| ())?;
            return Ok(());
        }
    };
    if envelope.v != PROTOCOL_VERSION {
        send_error(socket, "bad_envelope", "unsupported protocol version")
            .await
            .map_err(|_| ())?;
        return Ok(());
    }

    match envelope.message {
        ClientMessage::Hello { .. } => {
            send_error(socket, "bad_envelope", "hello was already sent")
                .await
                .map_err(|_| ())?;
        }
        ClientMessage::Op { op } => match state.hub.apply_op(session, peer, op) {
            Ok(sequenced) => {
                let _ = tx.send(ServerMessage::Op {
                    seq: sequenced.seq,
                    author: sequenced.author,
                    op: sequenced.op,
                });
            }
            Err(err) => {
                send_error(socket, live_code(&err), err.to_string())
                    .await
                    .map_err(|_| ())?;
            }
        },
        ClientMessage::Presence { presence } => {
            let _ = tx.send(ServerMessage::Presence {
                peer: peer.to_owned(),
                presence,
            });
        }
        ClientMessage::Lock { guids, locked } => {
            let _ = tx.send(ServerMessage::Lock {
                peer: peer.to_owned(),
                guids,
                locked,
            });
        }
        ClientMessage::Ack { .. } => {}
        ClientMessage::Checkpoint { commit, seq } => {
            match state.hub.set_checkpoint(session, &commit, seq) {
                Ok(checkpoint) => {
                    let _ = tx.send(ServerMessage::Checkpoint {
                        commit: checkpoint.commit,
                        seq: checkpoint.seq,
                    });
                }
                Err(err) => {
                    send_error(socket, live_code(&err), err.to_string())
                        .await
                        .map_err(|_| ())?;
                }
            }
        }
        ClientMessage::Ping => {
            send_message(socket, ServerMessage::Pong)
                .await
                .map_err(|_| ())?;
        }
    }
    Ok(())
}

async fn send_error(
    socket: &mut WebSocket,
    code: &str,
    message: impl Into<String>,
) -> Result<(), axum::Error> {
    send_message(socket, ServerMessage::error(code, message)).await
}

async fn send_message(socket: &mut WebSocket, message: ServerMessage) -> Result<(), axum::Error> {
    let text = serde_json::to_string(&server(message)).unwrap_or_else(|_| {
        r#"{"v":0,"type":"error","code":"internal","message":"could not serialize message"}"#.into()
    });
    socket.send(Message::Text(text.into())).await
}

fn live_code(err: &LiveError) -> &'static str {
    match err {
        LiveError::UnknownSession => "unknown_session",
        LiveError::BadToken => "bad_token",
        LiveError::UnknownPeer => "forbidden",
        LiveError::SessionFull => "session_full",
        LiveError::EmptyOpId | LiveError::EmptyOpKind => "bad_envelope",
        LiveError::OpTooLarge => "op_too_large",
        LiveError::DuplicateOp => "duplicate_op",
        LiveError::FutureSeq => "bad_seq",
        LiveError::BadInput(_) => "bad_envelope",
    }
}

#[cfg(test)]
mod tests {
    use super::constant_time_eq;

    #[test]
    fn constant_time_equality_matches_bytes() {
        assert!(constant_time_eq(b"correct horse battery staple", b"correct horse battery staple"));
        assert!(!constant_time_eq(b"correct horse battery staple", b"correct horse battery stapl"));
        assert!(!constant_time_eq(b"", b"x"));
        assert!(constant_time_eq(b"", b""));
    }
}
