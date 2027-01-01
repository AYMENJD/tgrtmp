// An RTMP(S) client that publishes a stream, as an RTMP encoder (OBS,
// ffmpeg) does: the simple handshake, the chunk stream, the protocol control
// messages and the AMF0 commands of NetConnection (connect, createStream) and
// NetStream (publish), per the Adobe RTMP spec.
//
// Threading model: one background reader thread services the socket (control
// messages, acknowledgements, pings, command results); media messages are
// written synchronously by the caller (at most one writer per client besides
// control replies, which are mutex-guarded). The socket never blocks: every
// wait is a poll with a bound, so a peer that stops answering can neither
// hang a connect, a send nor a close.
//
// Clean-room implementation written against the public RTMP/AMF0 specs.

#pragma once

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>
#include <vector>

#include "amf0.h"
#include "chunk.h"

namespace tgrtmp {

// The server answered, and does not take the stream: a wrong key, or one that
// is in use. Anything else that goes wrong is a plain std::runtime_error.
class Refused : public std::runtime_error {
  public:
    using std::runtime_error::runtime_error;
};

class Client : public std::enable_shared_from_this<Client> {
  public:
    struct Options {
        uint32_t out_chunk_size = 4096; // Fewer chunk headers than the default 128 bytes.
        uint32_t ack_window = 2500000;  // Our receive acknowledgement window, bytes.
        bool verify_tls = true;
        double connect_timeout_s = 15.0;
        double command_timeout_s = 10.0;
        // How long a send may make no progress at all before the connection
        // is given up (Telegram drops a publisher silent for 10 seconds).
        double send_timeout_s = 15.0;
        // Ends publish() early when another thread sets it.
        std::shared_ptr<const std::atomic<bool>> cancelled;
    };

    // Connect to an RTMP(S) server and start publishing a stream.
    // `url` is the RTMP application, e.g. "rtmps://dc4-1.rtmp.t.me/s/";
    // `key` is the stream key. Throws std::runtime_error on failure, Refused
    // when it was the server that said no.
    static std::shared_ptr<Client> publish(std::string_view url, std::string_view key,
                                           const Options &options);

    ~Client();

    Client(const Client &) = delete;
    Client &operator=(const Client &) = delete;

    // Send the onMetaData data message (its raw @setDataFrame AMF0 body).
    void send_metadata(std::string_view amf_body);

    // Send an audio (FLV tag body) message; timestamp in milliseconds.
    void send_audio(uint32_t timestamp_ms, std::string_view body);

    // Send a video (FLV tag body) message; timestamp in milliseconds.
    void send_video(uint32_t timestamp_ms, std::string_view body);

    // Send one video access unit straight from its Annex-B form: the stream
    // bytes are built in a single pass (the fused hot path, byte-identical
    // to send_video with a pre-wrapped body, ~8x fewer copies).
    void send_video_annexb(uint32_t timestamp_ms, bool keyframe, std::string_view annexb,
                           uint32_t composition_time);

    // Stop publishing and close the connection (safe to call twice). Returns
    // within about a second even if the peer stopped reading.
    void close();

    bool is_closed() const { return closed_.load(std::memory_order_acquire); }

    // The numeric IP address the connection reached, valid once connected.
    const std::string &remote() const { return remote_; }

    // Why the connection was closed; empty if closed without an error.
    std::string error() const {
        std::lock_guard<std::mutex> lock(state_mutex_);
        return error_;
    }

    // Resolve once the connection is closed, by us or by the server.
    // Returns false if it times out.
    bool await_close(double timeout_s);

  private:
    Client() = default;

    struct Transaction {
        uint32_t id = 0;
        std::mutex mutex;
        std::condition_variable cv;
        bool done = false;
        bool is_error = false;
        bool refused = false;
        std::string error;            // When is_error.
        std::vector<AmfValue> result; // The _result values after the transaction id.

        void complete(std::vector<AmfValue> values);
        void refuse(std::string message);
    };

    using Clock = std::chrono::steady_clock;

    bool cancelled() const { return options_.cancelled && options_.cancelled->load(); }
    // Waits for `done` in steps, so that a cancelled attempt ends soon.
    template <typename Done>
    bool wait_answer(std::condition_variable &cv, std::unique_lock<std::mutex> &lock, Done done);
    void tls_connect_(Clock::time_point deadline);
    void handshake_(Clock::time_point deadline);
    void run_reader();
    // One non-blocking transfer: the bytes moved, or an Io code.
    int try_read(char *buffer, size_t length);
    int try_write(const char *data, size_t length);
    // Waits for data and reads it; 0 at the end of the stream.
    int read_wait(char *buffer, size_t length, Clock::time_point deadline);
    bool read_some(); // One TLS/TCP read into the parser; false on EOF/error.
    void write_all(std::string_view data);
    void write_message(uint32_t chunk_stream, uint8_t type_id, uint32_t stream_id,
                       uint32_t timestamp_ms, std::string_view payload);
    void on_message(uint8_t type_id, uint32_t timestamp_ms, uint32_t stream_id,
                    std::string_view payload);
    void on_command(std::vector<AmfValue> &&values);
    void fail(const std::string &error);

    std::shared_ptr<Transaction> call(const std::string &name, std::vector<AmfValue> args,
                                      uint32_t stream_id, bool notify);

    // Waits for a transaction; throws std::runtime_error on error/timeout.
    std::vector<AmfValue> await(const std::shared_ptr<Transaction> &transaction);

    // "code description" of an onStatus-style info object.
    static std::string describe(const AmfValue *info);

    Options options_;
    bool tls_ = false;
    std::string host_, app_, tc_url_, key_;
    std::string remote_;      // The numeric address the connection reached.
    uint16_t port_ = 1935;

    int fd_ = -1;             // Platform socket.
    void *ssl_ = nullptr;     // SSL* (opaque here to keep OpenSSL out of the header).
    void *ssl_ctx_ = nullptr; // SSL_CTX*.

    ChunkWriter writer_;
    ChunkParser parser_;
    std::mutex write_mutex_;
    // OpenSSL forbids concurrent calls on one SSL object, and the reader
    // thread reads while the sender writes: each call holds this one (never
    // across a wait).
    std::mutex ssl_mutex_;
    std::atomic<int64_t> close_deadline_ms_{0}; // Set by close(): writers give up then.
    std::atomic<bool> closed_{false};
    std::atomic<bool> hung_up_{false}; // It was the server that closed the connection.
    mutable std::mutex state_mutex_;
    std::string error_;
    std::condition_variable closed_cv_;

    std::mutex transactions_mutex_;
    std::unordered_map<uint32_t, std::shared_ptr<Transaction>> transactions_;
    uint32_t next_transaction_ = 0;

    // The publishing onStatus promise: value empty on success, else the error.
    std::mutex publish_mutex_;
    std::condition_variable publish_cv_;
    bool publish_done_ = false;
    bool publish_ok_ = false;
    bool publish_refused_ = false;
    std::string publish_error_;

    uint32_t stream_id_ = 0;
    uint64_t bytes_received_ = 0;
    uint64_t bytes_acknowledged_ = 0;
    uint32_t peer_ack_window_ = 2500000;
    std::thread reader_;
};

// Connects, and lets another thread give the attempt up while it waits for
// the server. Resolving the name of the host can not be interrupted.
class Connector {
  public:
    std::shared_ptr<Client> connect(std::string_view url, std::string_view key,
                                    Client::Options options) {
        options.cancelled = cancelled_;
        return Client::publish(url, key, options);
    }
    void cancel() { cancelled_->store(true); }

  private:
    std::shared_ptr<std::atomic<bool>> cancelled_ = std::make_shared<std::atomic<bool>>(false);
};

} // namespace tgrtmp
