// SPDX-License-Identifier: GPL-3.0-or-later
//! One ordered live session: peers, sequence numbers and the replay buffer.

use std::collections::{BTreeSet, HashSet, VecDeque};

use thiserror::Error;

use crate::protocol::{Checkpoint, ClientOp, PeerId, SequencedOp, ServerMessage, SessionInfo};

#[derive(Debug, Error, PartialEq, Eq)]
pub enum LiveError {
    #[error("the session does not exist")]
    UnknownSession,
    #[error("the join token is not valid for this session")]
    BadToken,
    #[error("the peer is not in this session")]
    UnknownPeer,
    #[error("the session is full")]
    SessionFull,
    #[error("the operation id is empty")]
    EmptyOpId,
    #[error("the operation kind is empty")]
    EmptyOpKind,
    #[error("the operation is larger than the limit")]
    OpTooLarge,
    #[error("the operation id was already accepted")]
    DuplicateOp,
    #[error("last_seq is ahead of the session")]
    FutureSeq,
    #[error("bad input: {0}")]
    BadInput(String),
}

/// A live session. The fields are private so the server cannot assign sequence numbers itself.
#[derive(Debug)]
pub struct Session {
    info: SessionInfo,
    join_token: String,
    peers: BTreeSet<PeerId>,
    last_seq: u64,
    replay: VecDeque<SequencedOp>,
    seen_op_ids: HashSet<String>,
    max_replay: usize,
    max_op_bytes: usize,
    max_peers: usize,
    checkpoint: Option<Checkpoint>,
}

impl Session {
    pub fn new(
        info: SessionInfo,
        join_token: String,
        max_replay: usize,
        max_op_bytes: usize,
        max_peers: usize,
    ) -> Self {
        Self {
            info,
            join_token,
            peers: BTreeSet::new(),
            last_seq: 0,
            replay: VecDeque::new(),
            seen_op_ids: HashSet::new(),
            max_replay,
            max_op_bytes,
            max_peers,
            checkpoint: None,
        }
    }

    pub fn info(&self) -> &SessionInfo {
        &self.info
    }

    pub fn join_token(&self) -> &str {
        &self.join_token
    }

    pub fn last_seq(&self) -> u64 {
        self.last_seq
    }

    pub fn peers(&self) -> Vec<PeerId> {
        self.peers.iter().cloned().collect()
    }

    pub fn checkpoint(&self) -> Option<&Checkpoint> {
        self.checkpoint.as_ref()
    }

    pub fn has_peer(&self, peer: &str) -> bool {
        self.peers.contains(peer)
    }

    /// Add a peer and build the welcome message. A known peer may rejoin after a dropped socket.
    pub fn join(
        &mut self,
        session_id: &str,
        peer: &str,
        last_seq: Option<u64>,
    ) -> Result<ServerMessage, LiveError> {
        let peer = peer.trim();
        if peer.is_empty() {
            return Err(LiveError::BadInput("peer id is empty".into()));
        }
        if !self.peers.contains(peer) && self.peers.len() >= self.max_peers {
            return Err(LiveError::SessionFull);
        }

        let last = last_seq.unwrap_or(0);
        if last > self.last_seq {
            return Err(LiveError::FutureSeq);
        }

        let oldest = self.replay.front().map(|op| op.seq);
        let resync_required = if self.last_seq > last {
            oldest.is_none_or(|oldest| oldest > last.saturating_add(1))
        } else {
            false
        };
        let replay = self
            .replay
            .iter()
            .filter(|op| op.seq > last)
            .cloned()
            .collect();

        self.peers.insert(peer.to_owned());

        Ok(ServerMessage::Welcome {
            session: session_id.to_owned(),
            info: self.info.clone(),
            peer: peer.to_owned(),
            seq: self.last_seq,
            peers: self.peers(),
            checkpoint: self.checkpoint.clone(),
            replay,
            resync_required,
        })
    }

    pub fn leave(&mut self, peer: &str) -> bool {
        self.peers.remove(peer)
    }

    /// Assign the next sequence number and put the operation in the replay buffer.
    pub fn apply_op(&mut self, author: &str, op: ClientOp) -> Result<SequencedOp, LiveError> {
        if !self.peers.contains(author) {
            return Err(LiveError::UnknownPeer);
        }
        if op.op_id.trim().is_empty() {
            return Err(LiveError::EmptyOpId);
        }
        if op.kind.trim().is_empty() {
            return Err(LiveError::EmptyOpKind);
        }
        if self.seen_op_ids.contains(&op.op_id) {
            return Err(LiveError::DuplicateOp);
        }
        let size = serde_json::to_vec(&op)
            .map_err(|err| LiveError::BadInput(format!("operation cannot be serialized: {err}")))?
            .len();
        if size > self.max_op_bytes {
            return Err(LiveError::OpTooLarge);
        }

        let seq = self.last_seq + 1;
        let sequenced = SequencedOp {
            seq,
            author: author.to_owned(),
            op,
        };
        self.last_seq = seq;
        self.seen_op_ids.insert(sequenced.op.op_id.clone());
        self.replay.push_back(sequenced.clone());

        while self.replay.len() > self.max_replay {
            if let Some(dropped) = self.replay.pop_front() {
                self.seen_op_ids.remove(&dropped.op.op_id);
            }
        }

        Ok(sequenced)
    }

    /// Record the latest checkpoint. A checkpoint cannot point past the last accepted operation.
    pub fn set_checkpoint(&mut self, commit: &str, seq: u64) -> Result<Checkpoint, LiveError> {
        if commit.trim().is_empty() {
            return Err(LiveError::BadInput("checkpoint commit is empty".into()));
        }
        if seq > self.last_seq {
            return Err(LiveError::FutureSeq);
        }
        let checkpoint = Checkpoint {
            commit: commit.to_owned(),
            seq,
        };
        self.checkpoint = Some(checkpoint.clone());
        Ok(checkpoint)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::protocol::SessionInfo;

    fn info() -> SessionInfo {
        SessionInfo {
            project: "studio/house".into(),
            option: "main".into(),
            base_commit: "base".into(),
            mode: "auto".into(),
        }
    }

    fn session() -> Session {
        Session::new(info(), "join".into(), 8, 1024, 4)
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

    #[test]
    fn hello_is_not_an_operation_and_replay_is_ordered() {
        let mut s = session();
        let ServerMessage::Welcome { seq, replay, .. } = s.join("s_1", "p_1", None).unwrap() else {
            panic!("expected welcome");
        };
        assert_eq!(seq, 0);
        assert!(replay.is_empty());

        s.apply_op("p_1", op("o_1")).unwrap();
        s.apply_op("p_1", op("o_2")).unwrap();
        assert_eq!(s.last_seq(), 2);

        let ServerMessage::Welcome {
            seq,
            replay,
            resync_required,
            ..
        } = s.join("s_1", "p_2", Some(1)).unwrap()
        else {
            panic!("expected welcome");
        };
        assert_eq!(seq, 2);
        assert_eq!(replay.len(), 1);
        assert_eq!(replay[0].seq, 2);
        assert!(!resync_required);
    }

    #[test]
    fn duplicate_operation_ids_do_not_consume_a_sequence() {
        let mut s = session();
        s.join("s_1", "p_1", None).unwrap();
        s.apply_op("p_1", op("same")).unwrap();
        assert_eq!(s.apply_op("p_1", op("same")), Err(LiveError::DuplicateOp));
        assert_eq!(s.last_seq(), 1);
    }

    #[test]
    fn unknown_peer_cannot_write() {
        let mut s = session();
        s.join("s_1", "p_1", None).unwrap();
        assert_eq!(s.apply_op("p_2", op("o_1")), Err(LiveError::UnknownPeer));
    }

    #[test]
    fn oversized_operation_is_rejected() {
        let mut s = Session::new(info(), "join".into(), 8, 32, 4);
        s.join("s_1", "p_1", None).unwrap();
        let mut large = op("large");
        large.payload = serde_json::json!({ "text": "x".repeat(64) });
        assert_eq!(s.apply_op("p_1", large), Err(LiveError::OpTooLarge));
    }

    #[test]
    fn replay_trim_requires_resync() {
        let mut s = Session::new(info(), "join".into(), 2, 1024, 4);
        s.join("s_1", "p_1", None).unwrap();
        s.apply_op("p_1", op("o_1")).unwrap();
        s.apply_op("p_1", op("o_2")).unwrap();
        s.apply_op("p_1", op("o_3")).unwrap();

        let ServerMessage::Welcome {
            replay,
            resync_required,
            seq,
            ..
        } = s.join("s_1", "p_2", Some(0)).unwrap()
        else {
            panic!("expected welcome");
        };
        assert_eq!(seq, 3);
        assert_eq!(
            replay.iter().map(|op| op.seq).collect::<Vec<_>>(),
            vec![2, 3]
        );
        assert!(resync_required);
    }

    #[test]
    fn session_full_rejects_a_new_peer_but_allows_a_rejoin() {
        let mut s = Session::new(info(), "join".into(), 8, 1024, 1);
        s.join("s_1", "p_1", None).unwrap();
        assert_eq!(s.join("s_1", "p_2", None), Err(LiveError::SessionFull));
        assert!(s.join("s_1", "p_1", Some(0)).is_ok());
    }

    #[test]
    fn checkpoint_cannot_point_past_the_log() {
        let mut s = session();
        s.join("s_1", "p_1", None).unwrap();
        s.apply_op("p_1", op("o_1")).unwrap();
        assert_eq!(s.set_checkpoint("commit", 2), Err(LiveError::FutureSeq));
        let checkpoint = s.set_checkpoint("commit", 1).unwrap();
        assert_eq!(checkpoint.seq, 1);
        assert_eq!(s.checkpoint(), Some(&checkpoint));
    }
}
