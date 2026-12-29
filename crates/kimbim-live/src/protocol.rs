// SPDX-License-Identifier: GPL-3.0-or-later
//! JSON envelopes for live protocol v0. See `protocol/live-v0.md`.

use serde::{Deserialize, Serialize};

pub type PeerId = String;

/// A live session is bound to one project option and one base commit.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct SessionInfo {
    pub project: String,
    pub option: String,
    pub base_commit: String,
    /// `auto` (send and apply as edits happen) or `manual` (hold, push/pull, with locks).
    #[serde(default = "default_mode")]
    pub mode: String,
}

pub fn default_mode() -> String {
    "auto".to_string()
}

pub fn default_locked() -> bool {
    true
}

/// A durable checkpoint written by a client to the session branch.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Checkpoint {
    pub commit: String,
    pub seq: u64,
}

/// An operation as the client sends it. The server adds `seq` and `author`.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct ClientOp {
    pub op_id: String,
    pub base: String,
    pub kind: String,
    #[serde(default)]
    pub payload: serde_json::Value,
    #[serde(default)]
    pub sent_at: Option<i64>,
}

/// An operation after the server assigned an order.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct SequencedOp {
    pub seq: u64,
    pub author: PeerId,
    pub op: ClientOp,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Cursor3 {
    pub x: f64,
    pub y: f64,
    pub z: f64,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Camera {
    pub eye: [f64; 3],
    pub target: [f64; 3],
    #[serde(default)]
    pub fov: Option<f64>,
}

/// Ephemeral collaboration state. This is never written to Git.
#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct Presence {
    #[serde(default)]
    pub selection: Vec<String>,
    #[serde(default)]
    pub cursor: Option<Cursor3>,
    #[serde(default)]
    pub camera: Option<Camera>,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum ClientMessage {
    Hello {
        session: String,
        token: String,
        peer: PeerId,
        #[serde(default)]
        last_seq: Option<u64>,
    },
    Op {
        op: ClientOp,
    },
    Presence {
        presence: Presence,
    },
    /// Ephemeral soft lock on objects the sender is editing (manual mode).
    Lock {
        guids: Vec<String>,
        #[serde(default = "default_locked")]
        locked: bool,
    },
    Ack {
        seq: u64,
    },
    Checkpoint {
        commit: String,
        seq: u64,
    },
    Ping,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum ServerMessage {
    Welcome {
        session: String,
        info: SessionInfo,
        peer: PeerId,
        seq: u64,
        peers: Vec<PeerId>,
        checkpoint: Option<Checkpoint>,
        replay: Vec<SequencedOp>,
        resync_required: bool,
    },
    Op {
        seq: u64,
        author: PeerId,
        op: ClientOp,
    },
    Presence {
        peer: PeerId,
        presence: Presence,
    },
    /// Ephemeral soft lock announcement; no sequence number and never replayed.
    Lock {
        peer: PeerId,
        guids: Vec<String>,
        locked: bool,
    },
    PeerJoined {
        peer: PeerId,
    },
    PeerLeft {
        peer: PeerId,
    },
    Checkpoint {
        commit: String,
        seq: u64,
    },
    Pong,
    Error {
        code: String,
        message: String,
    },
}

impl ServerMessage {
    pub fn error(code: impl Into<String>, message: impl Into<String>) -> Self {
        Self::Error {
            code: code.into(),
            message: message.into(),
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ClientEnvelope {
    pub v: u8,
    #[serde(flatten)]
    pub message: ClientMessage,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ServerEnvelope {
    pub v: u8,
    #[serde(flatten)]
    pub message: ServerMessage,
}

pub const PROTOCOL_VERSION: u8 = 0;

pub fn server(message: ServerMessage) -> ServerEnvelope {
    ServerEnvelope {
        v: PROTOCOL_VERSION,
        message,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn client_envelope_round_trips() {
        let text = r#"{
            "v": 0,
            "type": "hello",
            "session": "s_1",
            "token": "j_1",
            "peer": "p_1"
        }"#;
        let envelope: ClientEnvelope = serde_json::from_str(text).unwrap();
        assert_eq!(envelope.v, 0);
        match envelope.message {
            ClientMessage::Hello {
                session,
                token,
                peer,
                last_seq,
            } => {
                assert_eq!(session, "s_1");
                assert_eq!(token, "j_1");
                assert_eq!(peer, "p_1");
                assert_eq!(last_seq, None);
            }
            other => panic!("unexpected message: {other:?}"),
        }
    }

    #[test]
    fn server_envelope_includes_version_and_type() {
        let text = serde_json::to_string(&server(ServerMessage::Pong)).unwrap();
        assert_eq!(text, r#"{"v":0,"type":"pong"}"#);
    }

    #[test]
    fn op_payload_is_opaque() {
        let text = r#"{
            "v": 0,
            "type": "op",
            "op": {
                "op_id": "o_1",
                "base": "b3:abc",
                "kind": "record.delta",
                "payload": {"records": []}
            }
        }"#;
        let envelope: ClientEnvelope = serde_json::from_str(text).unwrap();
        match envelope.message {
            ClientMessage::Op { op } => {
                assert_eq!(op.op_id, "o_1");
                assert_eq!(op.kind, "record.delta");
                assert_eq!(op.payload["records"], serde_json::json!([]));
            }
            other => panic!("unexpected message: {other:?}"),
        }
    }
}
