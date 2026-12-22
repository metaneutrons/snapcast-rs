#![deny(unsafe_code)]
#![warn(clippy::redundant_closure)]
#![warn(clippy::implicit_clone)]
#![warn(clippy::uninlined_format_args)]
#![warn(missing_docs)]

//! Snapcast client library — embeddable synchronized multiroom audio client.
//!
//! See also: [`snapcast-server`](https://docs.rs/snapcast-server) for the server library.
//!
//! # Example
//! ```no_run
//! use snapcast_client::{SnapClient, ClientConfig, ClientEvent, ClientCommand};
//!
//! # async fn example() -> anyhow::Result<()> {
//! let config = ClientConfig::default();
//! let (mut client, mut events, mut audio_rx) = SnapClient::new(config);
//! let cmd = client.command_sender();
//!
//! // React to events in a separate task
//! tokio::spawn(async move {
//!     while let Some(event) = events.recv().await {
//!         match event {
//!             ClientEvent::VolumeChanged { volume, muted } => {
//!                 println!("Volume: {volume}, muted: {muted}");
//!             }
//!             _ => {}
//!         }
//!     }
//! });
//!
//! // Stop on Ctrl-C
//! let stop = cmd.clone();
//! tokio::spawn(async move {
//!     tokio::signal::ctrl_c().await.ok();
//!     stop.send(ClientCommand::Stop).await.ok();
//! });
//!
//! client.run().await?;
//! # Ok(())
//! # }
//! ```

pub mod config;
pub mod connection;
pub(crate) mod controller;
#[cfg(feature = "encryption")]
pub(crate) mod crypto;
pub mod decoder;
pub(crate) mod double_buffer;
pub mod stream;
pub mod time_provider;

#[cfg(feature = "resampler")]
pub mod resampler;

use tokio::sync::mpsc;

const EVENT_CHANNEL_SIZE: usize = 256;
const COMMAND_CHANNEL_SIZE: usize = 64;
const AUDIO_CHANNEL_SIZE: usize = 256;

// Re-export proto types that embedders need
#[cfg(feature = "custom-protocol")]
pub use snapcast_proto::CustomMessage;
pub use snapcast_proto::SampleFormat;
pub use snapcast_proto::{DEFAULT_STREAM_PORT, PROTOCOL_VERSION};

/// Interleaved f32 audio frame produced by the client library.
#[derive(Debug, Clone)]
pub struct AudioFrame {
    /// Interleaved f32 samples (channel-interleaved).
    pub samples: Vec<f32>,
    /// Sample rate in Hz.
    pub sample_rate: u32,
    /// Number of channels.
    pub channels: u16,
    /// Server timestamp in microseconds (for sync).
    pub timestamp_usec: i64,
}

/// Events emitted by the client to the consumer.
#[derive(Debug, Clone)]
pub enum ClientEvent {
    /// Connected to server.
    Connected {
        /// Server hostname or IP.
        host: String,
        /// Server port.
        port: u16,
    },
    /// Disconnected from server.
    Disconnected {
        /// Reason for disconnection.
        reason: String,
    },
    /// Audio stream started with the given format.
    StreamStarted {
        /// Codec name (e.g. "flac", "opus").
        codec: String,
        /// PCM sample format.
        format: SampleFormat,
    },
    /// Server settings received or updated.
    ServerSettings {
        /// Playout buffer in milliseconds.
        buffer_ms: i32,
        /// Additional latency in milliseconds.
        latency: i32,
        /// Volume (0–100).
        volume: u16,
        /// Mute state.
        muted: bool,
    },
    /// Volume changed (from server or local).
    VolumeChanged {
        /// Volume (0–100).
        volume: u16,
        /// Mute state.
        muted: bool,
    },
    /// Time sync completed.
    TimeSyncComplete {
        /// Clock difference to server in milliseconds.
        diff_ms: f64,
    },
    #[cfg(feature = "custom-protocol")]
    /// Custom message received from server.
    CustomMessage(snapcast_proto::CustomMessage),
}

/// Commands the consumer sends to the client.
#[derive(Debug, Clone)]
pub enum ClientCommand {
    /// Set volume (0–100) and mute state.
    SetVolume {
        /// Volume (0–100).
        volume: u16,
        /// Mute state.
        muted: bool,
    },
    /// Send a custom message to the server.
    #[cfg(feature = "custom-protocol")]
    SendCustom(snapcast_proto::CustomMessage),
    /// Stop the client gracefully.
    Stop,
}

/// Version of this library, sent in Hello unless the embedder sets its own.
const VERSION: &str = env!("CARGO_PKG_VERSION");

/// Configuration for the embeddable client.
#[derive(Debug, Clone)]
pub struct ClientConfig {
    /// Connection scheme. Only "tcp" is supported for audio streaming.
    pub scheme: String,
    /// Server hostname or IP (empty = mDNS discovery).
    pub host: String,
    /// Server port. Default: 1704.
    pub port: u16,
    /// Optional authentication for Hello handshake.
    pub auth: Option<crate::config::Auth>,
    /// Server CA certificate for TLS verification.
    #[cfg(feature = "tls")]
    pub server_certificate: Option<std::path::PathBuf>,
    /// Client certificate (PEM).
    #[cfg(feature = "tls")]
    pub certificate: Option<std::path::PathBuf>,
    /// Client private key (PEM).
    #[cfg(feature = "tls")]
    pub certificate_key: Option<std::path::PathBuf>,
    /// Password for encrypted private key.
    #[cfg(feature = "tls")]
    pub key_password: Option<String>,
    /// Instance id (for multiple clients on one host).
    pub instance: u32,
    /// Unique host identifier (default: MAC address).
    pub host_id: String,
    /// Additional latency in milliseconds (subtracted from buffer).
    pub latency: i32,
    /// Client name sent in Hello. Default: "Snapclient".
    pub client_name: String,
    /// Pre-shared key for f32lz4 decryption. `None` = auto-detect from env SNAPCAST_PSK.
    #[cfg(feature = "encryption")]
    pub encryption_psk: Option<String>,
}

impl Default for ClientConfig {
    fn default() -> Self {
        Self {
            scheme: snapcast_proto::SCHEME_TCP.into(),
            host: String::new(),
            port: snapcast_proto::DEFAULT_STREAM_PORT,
            auth: None,
            #[cfg(feature = "tls")]
            server_certificate: None,
            #[cfg(feature = "tls")]
            certificate: None,
            #[cfg(feature = "tls")]
            certificate_key: None,
            #[cfg(feature = "tls")]
            key_password: None,
            instance: 1,
            host_id: String::new(),
            latency: 0,
            client_name: snapcast_proto::DEFAULT_CLIENT_NAME.into(),
            #[cfg(feature = "encryption")]
            encryption_psk: None,
        }
    }
}

/// The embeddable Snapcast client.
pub struct SnapClient {
    config: ClientConfig,
    client_version: String,
    event_tx: mpsc::Sender<ClientEvent>,
    command_tx: mpsc::Sender<ClientCommand>,
    command_rx: Option<mpsc::Receiver<ClientCommand>>,
    audio_tx: mpsc::Sender<AudioFrame>,
    /// Shared time provider — accessible by the binary for audio output.
    pub time_provider: std::sync::Arc<std::sync::Mutex<time_provider::TimeProvider>>,
    /// Shared stream — accessible by the binary for audio output.
    pub stream: std::sync::Arc<std::sync::Mutex<stream::Stream>>,
}

impl SnapClient {
    /// Create a new client. Returns the client, event receiver, and audio output receiver.
    pub fn new(
        config: ClientConfig,
    ) -> (
        Self,
        mpsc::Receiver<ClientEvent>,
        mpsc::Receiver<AudioFrame>,
    ) {
        let (event_tx, event_rx) = mpsc::channel(EVENT_CHANNEL_SIZE);
        let (command_tx, command_rx) = mpsc::channel(COMMAND_CHANNEL_SIZE);
        let (audio_tx, audio_rx) = mpsc::channel(AUDIO_CHANNEL_SIZE);
        let time_provider =
            std::sync::Arc::new(std::sync::Mutex::new(time_provider::TimeProvider::new()));
        let stream = std::sync::Arc::new(std::sync::Mutex::new(stream::Stream::new(
            SampleFormat::default(),
        )));
        let client = Self {
            config,
            client_version: VERSION.into(),
            event_tx,
            command_tx,
            command_rx: Some(command_rx),
            audio_tx,
            time_provider,
            stream,
        };
        (client, event_rx, audio_rx)
    }

    /// Get a cloneable command sender.
    pub fn command_sender(&self) -> mpsc::Sender<ClientCommand> {
        self.command_tx.clone()
    }

    /// Set the client version sent in Hello, which user interfaces show next to
    /// [`ClientConfig::client_name`]. Default: the version of this library.
    /// Takes effect at the next [`SnapClient::run`].
    pub fn set_client_version(&mut self, version: impl Into<String>) {
        self.client_version = version.into();
    }

    /// Run the client. Blocks until stopped or a fatal error occurs.
    pub async fn run(&mut self) -> anyhow::Result<()> {
        let command_rx = self
            .command_rx
            .take()
            .ok_or_else(|| anyhow::anyhow!("run() already called"))?;

        let mut ctrl = controller::Controller::new(
            self.config.clone(),
            self.client_version.clone(),
            self.event_tx.clone(),
            command_rx,
            self.audio_tx.clone(),
            std::sync::Arc::clone(&self.time_provider),
            std::sync::Arc::clone(&self.stream),
        )?;
        ctrl.run().await
    }
}

#[cfg(test)]
mod tests {
    use std::time::Duration;

    use snapcast_proto::message::base::BaseMessage;
    use snapcast_proto::message::factory::{self, MessagePayload};
    use snapcast_proto::message::hello::Hello;
    use tokio::io::AsyncReadExt;
    use tokio::net::TcpListener;

    use super::*;

    #[tokio::test]
    async fn run_rejects_websocket_audio_scheme() {
        let config = ClientConfig {
            scheme: snapcast_proto::SCHEME_WS.into(),
            host: "localhost".into(),
            port: snapcast_proto::DEFAULT_HTTP_PORT,
            ..ClientConfig::default()
        };
        let (mut client, _events, _audio_rx) = SnapClient::new(config);

        let err = client.run().await.unwrap_err();
        assert!(err.to_string().contains("websocket audio transport"));
    }

    /// Runs a client against a local listener and returns the Hello it sends.
    async fn received_hello(client_version: Option<&str>) -> Hello {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let config = ClientConfig {
            host: "127.0.0.1".into(),
            port: listener.local_addr().unwrap().port(),
            client_name: "embedder".into(),
            ..ClientConfig::default()
        };
        let (mut client, _events, _audio_rx) = SnapClient::new(config);
        if let Some(version) = client_version {
            client.set_client_version(version);
        }

        let read_hello = async {
            let (mut socket, _) = listener.accept().await.unwrap();
            let mut header = [0u8; BaseMessage::HEADER_SIZE];
            socket.read_exact(&mut header).await.unwrap();
            let base = BaseMessage::read_from(&mut header.as_slice()).unwrap();
            let mut payload = vec![0u8; base.size as usize];
            socket.read_exact(&mut payload).await.unwrap();
            match factory::deserialize(base, &payload).unwrap().payload {
                MessagePayload::Hello(hello) => hello,
                other => panic!("expected Hello, got {other:?}"),
            }
        };
        tokio::select! {
            hello = tokio::time::timeout(Duration::from_secs(5), read_hello) => {
                hello.expect("no Hello received")
            }
            result = client.run() => panic!("client stopped early: {result:?}"),
        }
    }

    #[tokio::test]
    async fn hello_has_the_library_version_by_default() {
        let hello = received_hello(None).await;
        assert_eq!(hello.client_name, "embedder");
        assert_eq!(hello.version, env!("CARGO_PKG_VERSION"));
    }

    #[tokio::test]
    async fn hello_has_the_version_of_the_embedder() {
        let hello = received_hello(Some("1.2.3-embedder")).await;
        assert_eq!(hello.client_name, "embedder");
        assert_eq!(hello.version, "1.2.3-embedder");
    }
}
