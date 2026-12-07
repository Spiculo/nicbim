// SPDX-License-Identifier: GPL-3.0-or-later
//! Ordered live-session state for the NicBim live protocol v0.
//!
//! The library is transport-neutral. `session` owns ordering, replay and checkpoint metadata;
//! `protocol` owns the JSON envelopes; `hub` owns the in-memory session directory.

pub mod hub;
pub mod protocol;
pub mod session;

pub use hub::Hub;
pub use protocol::{
    Camera, Checkpoint, ClientMessage, ClientOp, Cursor3, PeerId, Presence, SequencedOp,
    ServerMessage, SessionInfo,
};
pub use session::{LiveError, Session};

/// The default maximum number of operations kept for reconnect replay.
pub const DEFAULT_MAX_REPLAY: usize = 4096;
/// The default maximum serialized operation size.
pub const DEFAULT_MAX_OP_BYTES: usize = 256 * 1024;
/// The default maximum number of peers in one session.
pub const DEFAULT_MAX_PEERS: usize = 32;
