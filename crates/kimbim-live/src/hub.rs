// SPDX-License-Identifier: GPL-3.0-or-later
//! In-memory session directory. One process owns the ordered sessions; durable history is Git.

use std::collections::HashMap;
use std::sync::Mutex;

use uuid::Uuid;

use crate::protocol::{Checkpoint, ClientOp, SequencedOp, ServerMessage, SessionInfo};
use crate::session::{LiveError, Session};
use crate::{DEFAULT_MAX_OP_BYTES, DEFAULT_MAX_PEERS, DEFAULT_MAX_REPLAY};

#[derive(Debug)]
pub struct Hub {
    sessions: Mutex<HashMap<String, Session>>,
    max_replay: usize,
    max_op_bytes: usize,
    max_peers: usize,
}

impl Default for Hub {
    fn default() -> Self {
        Self::new(DEFAULT_MAX_REPLAY, DEFAULT_MAX_OP_BYTES, DEFAULT_MAX_PEERS)
    }
}

impl Hub {
    pub fn new(max_replay: usize, max_op_bytes: usize, max_peers: usize) -> Self {
        Self {
            sessions: Mutex::new(HashMap::new()),
            max_replay,
            max_op_bytes,
            max_peers,
        }
    }

    /// Create a session and return `(session_id, join_token)`.
    pub fn create(&self, info: SessionInfo) -> (String, String) {
        let session_id = format!("s_{}", Uuid::new_v4().simple());
        let join_token = format!("j_{}", Uuid::new_v4().simple());
        let session = Session::new(
            info,
            join_token.clone(),
            self.max_replay,
            self.max_op_bytes,
            self.max_peers,
        );
        self.sessions
            .lock()
            .expect("live hub lock poisoned")
            .insert(session_id.clone(), session);
        (session_id, join_token)
    }

    pub fn exists(&self, session_id: &str) -> bool {
        self.sessions
            .lock()
            .expect("live hub lock poisoned")
            .contains_key(session_id)
    }

    pub fn info(&self, session_id: &str) -> Option<SessionInfo> {
        self.sessions
            .lock()
            .expect("live hub lock poisoned")
            .get(session_id)
            .map(|session| session.info().clone())
    }

    pub fn join(
        &self,
        session_id: &str,
        token: &str,
        peer: &str,
        last_seq: Option<u64>,
    ) -> Result<ServerMessage, LiveError> {
        let mut sessions = self.sessions.lock().expect("live hub lock poisoned");
        let session = sessions
            .get_mut(session_id)
            .ok_or(LiveError::UnknownSession)?;
        if session.join_token() != token {
            return Err(LiveError::BadToken);
        }
        session.join(session_id, peer, last_seq)
    }

    pub fn apply_op(
        &self,
        session_id: &str,
        author: &str,
        op: ClientOp,
    ) -> Result<SequencedOp, LiveError> {
        let mut sessions = self.sessions.lock().expect("live hub lock poisoned");
        let session = sessions
            .get_mut(session_id)
            .ok_or(LiveError::UnknownSession)?;
        session.apply_op(author, op)
    }

    pub fn set_checkpoint(
        &self,
        session_id: &str,
        commit: &str,
        seq: u64,
    ) -> Result<Checkpoint, LiveError> {
        let mut sessions = self.sessions.lock().expect("live hub lock poisoned");
        let session = sessions
            .get_mut(session_id)
            .ok_or(LiveError::UnknownSession)?;
        session.set_checkpoint(commit, seq)
    }

    pub fn leave(&self, session_id: &str, peer: &str) -> bool {
        let mut sessions = self.sessions.lock().expect("live hub lock poisoned");
        sessions
            .get_mut(session_id)
            .is_some_and(|session| session.leave(peer))
    }

    /// Remove a session whose last peer left. Returns true when the session was removed.
    pub fn remove_if_empty(&self, session_id: &str) -> bool {
        let mut sessions = self.sessions.lock().expect("live hub lock poisoned");
        let empty = sessions
            .get(session_id)
            .is_some_and(|session| session.peers().is_empty());
        if empty {
            sessions.remove(session_id);
        }
        empty
    }

    pub fn last_seq(&self, session_id: &str) -> Option<u64> {
        self.sessions
            .lock()
            .expect("live hub lock poisoned")
            .get(session_id)
            .map(|session| session.last_seq())
    }

    pub fn peers(&self, session_id: &str) -> Option<Vec<String>> {
        self.sessions
            .lock()
            .expect("live hub lock poisoned")
            .get(session_id)
            .map(|session| session.peers())
    }

    pub fn has_peer(&self, session_id: &str, peer: &str) -> bool {
        self.sessions
            .lock()
            .expect("live hub lock poisoned")
            .get(session_id)
            .is_some_and(|session| session.has_peer(peer))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn info() -> SessionInfo {
        SessionInfo {
            project: "studio/house".into(),
            option: "main".into(),
            base_commit: "base".into(),
            mode: "auto".into(),
        }
    }

    fn op(id: &str) -> ClientOp {
        ClientOp {
            op_id: id.into(),
            base: "b3:base".into(),
            kind: "record.delta".into(),
            payload: serde_json::json!({}),
            sent_at: None,
        }
    }

    #[test]
    fn create_join_and_order() {
        let hub = Hub::default();
        let (session, token) = hub.create(info());
        let ServerMessage::Welcome { seq, .. } = hub.join(&session, &token, "p_1", None).unwrap()
        else {
            panic!("expected welcome");
        };
        assert_eq!(seq, 0);
        assert_eq!(hub.apply_op(&session, "p_1", op("o_1")).unwrap().seq, 1);
        assert_eq!(hub.last_seq(&session), Some(1));
        assert!(hub.has_peer(&session, "p_1"));
    }

    #[test]
    fn wrong_token_and_unknown_session_are_rejected() {
        let hub = Hub::default();
        let (session, _) = hub.create(info());
        assert_eq!(
            hub.join(&session, "wrong", "p_1", None),
            Err(LiveError::BadToken)
        );
        assert_eq!(
            hub.join("missing", "wrong", "p_1", None),
            Err(LiveError::UnknownSession)
        );
    }

    #[test]
    fn leave_removes_a_peer() {
        let hub = Hub::default();
        let (session, token) = hub.create(info());
        hub.join(&session, &token, "p_1", None).unwrap();
        assert!(hub.leave(&session, "p_1"));
        assert!(!hub.has_peer(&session, "p_1"));
    }
}
