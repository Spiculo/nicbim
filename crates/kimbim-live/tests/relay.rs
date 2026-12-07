// SPDX-License-Identifier: GPL-3.0-or-later
//! End-to-end smoke test for the development relay.

use std::process::{Child, Command, Stdio};
use std::time::Duration;

use futures_util::{SinkExt, StreamExt};
use serde_json::Value;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpStream;
use tokio_tungstenite::tungstenite::Message;
use tokio_tungstenite::{MaybeTlsStream, WebSocketStream, connect_async};

use kimbim_live::protocol::{
    ClientEnvelope, ClientMessage, ClientOp, PROTOCOL_VERSION, ServerEnvelope, ServerMessage,
};

type Ws = WebSocketStream<MaybeTlsStream<TcpStream>>;

struct ChildGuard(Child);

impl Drop for ChildGuard {
    fn drop(&mut self) {
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

fn free_addr() -> String {
    let listener = std::net::TcpListener::bind("127.0.0.1:0").expect("free port");
    let addr = listener.local_addr().expect("local addr");
    drop(listener);
    addr.to_string()
}

fn start_server(addr: &str) -> ChildGuard {
    let child = Command::new(env!("CARGO_BIN_EXE_kimbim-live"))
        .env("LIVE_DEV_TOKEN", "test")
        .env("LIVE_ADDR", addr)
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .expect("spawn kimbim-live");
    ChildGuard(child)
}

async fn wait_for_server(addr: &str) {
    for _ in 0..100 {
        if TcpStream::connect(addr).await.is_ok() {
            return;
        }
        tokio::time::sleep(Duration::from_millis(50)).await;
    }
    panic!("kimbim-live did not start on {addr}");
}

async fn http_post(addr: &str, path: &str, token: &str, body: &str) -> (u16, String) {
    let mut stream = TcpStream::connect(addr).await.expect("connect");
    let request = format!(
        "POST {path} HTTP/1.1\r\nHost: {addr}\r\nConnection: close\r\n\
         Content-Type: application/json\r\nAuthorization: Bearer {token}\r\n\
         Content-Length: {}\r\n\r\n{body}",
        body.len()
    );
    stream.write_all(request.as_bytes()).await.expect("write");
    let mut response = Vec::new();
    stream.read_to_end(&mut response).await.expect("read");
    let response = String::from_utf8(response).expect("utf-8");
    let (head, body) = response.split_once("\r\n\r\n").expect("http response");
    let status = head
        .lines()
        .next()
        .and_then(|line| line.split_whitespace().nth(1))
        .and_then(|value| value.parse().ok())
        .expect("status code");
    (status, body.to_owned())
}

async fn send_client(ws: &mut Ws, message: ClientMessage) {
    let envelope = ClientEnvelope {
        v: PROTOCOL_VERSION,
        message,
    };
    ws.send(Message::Text(
        serde_json::to_string(&envelope).unwrap().into(),
    ))
    .await
    .expect("send");
}

async fn next_message(ws: &mut Ws) -> ServerMessage {
    loop {
        let message = ws
            .next()
            .await
            .expect("socket closed")
            .expect("socket error");
        match message {
            Message::Text(text) => {
                let envelope: ServerEnvelope =
                    serde_json::from_str(text.as_str()).expect("server envelope");
                assert_eq!(envelope.v, PROTOCOL_VERSION);
                return envelope.message;
            }
            Message::Ping(_) | Message::Pong(_) => continue,
            other => panic!("unexpected server frame: {other:?}"),
        }
    }
}

fn op(id: &str) -> ClientOp {
    ClientOp {
        op_id: id.into(),
        base: "b3:base".into(),
        kind: "record.delta".into(),
        payload: serde_json::json!({ "records": [] }),
        sent_at: None,
    }
}

#[tokio::test]
async fn two_peers_exchange_an_ordered_op_and_a_late_peer_replays_it() {
    let addr = free_addr();
    let _server = start_server(&addr);
    wait_for_server(&addr).await;

    let body = r#"{"project":"studio/house","option":"main","base_commit":"abc"}"#;
    let (status, response) = http_post(&addr, "/sessions", "test", body).await;
    assert_eq!(status, 200, "{response}");
    let created: Value = serde_json::from_str(&response).expect("session json");
    let session = created["session"].as_str().expect("session").to_owned();
    let token = created["join_token"].as_str().expect("token").to_owned();

    let (mut a, _) = connect_async(format!("ws://{addr}/ws"))
        .await
        .expect("a connects");
    send_client(
        &mut a,
        ClientMessage::Hello {
            session: session.clone(),
            token: token.clone(),
            peer: "p_1".into(),
            last_seq: None,
        },
    )
    .await;
    let welcome_a = next_message(&mut a).await;
    match welcome_a {
        ServerMessage::Welcome { seq, peers, .. } => {
            assert_eq!(seq, 0);
            assert_eq!(peers, vec!["p_1".to_owned()]);
        }
        other => panic!("unexpected welcome: {other:?}"),
    }

    let (mut b, _) = connect_async(format!("ws://{addr}/ws"))
        .await
        .expect("b connects");
    send_client(
        &mut b,
        ClientMessage::Hello {
            session: session.clone(),
            token: token.clone(),
            peer: "p_2".into(),
            last_seq: None,
        },
    )
    .await;
    let welcome_b = next_message(&mut b).await;
    match welcome_b {
        ServerMessage::Welcome { peers, .. } => {
            assert_eq!(peers, vec!["p_1".to_owned(), "p_2".to_owned()]);
        }
        other => panic!("unexpected welcome: {other:?}"),
    }
    assert_eq!(
        next_message(&mut a).await,
        ServerMessage::PeerJoined { peer: "p_2".into() }
    );

    send_client(&mut a, ClientMessage::Op { op: op("o_1") }).await;

    let from_a = next_message(&mut a).await;
    let from_b = next_message(&mut b).await;
    assert_eq!(from_a, from_b);
    match from_a {
        ServerMessage::Op { seq, author, op } => {
            assert_eq!(seq, 1);
            assert_eq!(author, "p_1");
            assert_eq!(op.op_id, "o_1");
        }
        other => panic!("unexpected op: {other:?}"),
    }

    let (mut c, _) = connect_async(format!("ws://{addr}/ws"))
        .await
        .expect("c connects");
    send_client(
        &mut c,
        ClientMessage::Hello {
            session,
            token,
            peer: "p_3".into(),
            last_seq: Some(0),
        },
    )
    .await;
    let welcome_c = next_message(&mut c).await;
    match welcome_c {
        ServerMessage::Welcome {
            seq,
            replay,
            resync_required,
            ..
        } => {
            assert_eq!(seq, 1);
            assert_eq!(replay.len(), 1);
            assert_eq!(replay[0].seq, 1);
            assert!(!resync_required);
        }
        other => panic!("unexpected late welcome: {other:?}"),
    }
}
