#include "publisher.h"

#include <algorithm>
#include <chrono>
#include <cmath>

#include "flv.h"
#include "h264.h"

namespace tgrtmp {

namespace {

// A source further ahead than this (past the look-ahead) is not waited for:
// Telegram's server drops a publisher that stays silent for 10 seconds.
constexpr int64_t MAX_SILENCE_MS = 8000;

// The look-ahead bounds the queues by time, which frames that all carry the
// same timestamp never use up: this bounds their memory as well.
constexpr size_t MAX_QUEUED = 64 * 1024 * 1024;

} // namespace

Publisher::Publisher(Options options) : options_(options) {
    running_.store(true, std::memory_order_release);
    sender_ = std::thread([this] { run_sender(); });
}

Publisher::~Publisher() { stop(); }

void Publisher::stop() {
    if (!running_.exchange(false, std::memory_order_acq_rel))
        return;
    {
        std::lock_guard<std::mutex> lock(mutex_);
        stopping_ = true;
        client_.reset();
        generation_++;
        clear_queues();
    }
    sender_cv_.notify_all();
    feed_cv_.notify_all();
    if (sender_.joinable())
        sender_.join();
    // Nothing logs anymore. The logger often refers back to the owner of
    // this publisher: letting go of it here breaks that cycle.
    set_logger(nullptr);
}

int64_t Publisher::steady_ms() const {
    return std::chrono::duration_cast<std::chrono::milliseconds>(
               std::chrono::steady_clock::now().time_since_epoch())
        .count();
}

void Publisher::warn(std::string_view message) {
    warnings_.fetch_add(1, std::memory_order_relaxed);
    {
        std::lock_guard<std::mutex> lock(warn_mutex_);
        pending_warnings_.emplace_back(message);
    }
}

void Publisher::set_logger(Logger logger, void *object) {
    std::shared_ptr<const Logger> next;
    if (logger)
        next = std::make_shared<const Logger>(std::move(logger));
    else
        object = nullptr;
    {
        std::lock_guard<std::mutex> lock(warn_mutex_);
        logger_obj_.store(object, std::memory_order_release);
        logger_.swap(next);
        if (!logger_)
            pending_warnings_.clear();
    }
    // The previous logger dies here, outside the lock: releasing its Python
    // callable may run any code.
}

void Publisher::flush_warnings() {
    std::vector<std::string> pending;
    std::shared_ptr<const Logger> logger; // Outlives a concurrent set_logger.
    {
        std::lock_guard<std::mutex> lock(warn_mutex_);
        if (pending_warnings_.empty())
            return;
        pending.swap(pending_warnings_);
        logger = logger_;
    }
    if (!logger)
        return;
    for (const std::string &message : pending)
        (*logger)(message);
}

bool Publisher::drain(double timeout_s) {
    std::unique_lock<std::mutex> lock(mutex_);
    const int64_t deadline = steady_ms() + static_cast<int64_t>(timeout_s * 1000.0);
    while (running_.load(std::memory_order_acquire)) {
        if (client_ == nullptr)
            return false;
        if (audio_queue_.empty() && video_queue_.empty() && metadata_queue_.empty() && !sending_)
            return true;
        int64_t now = steady_ms();
        if (now >= deadline)
            return false;
        feed_cv_.wait_for(lock, std::chrono::milliseconds(std::min<int64_t>(deadline - now, 50)));
    }
    return false;
}

bool Publisher::connected() const {
    std::lock_guard<std::mutex> lock(mutex_);
    return client_ != nullptr && !client_->is_closed();
}

int64_t Publisher::av_skew_ms() const {
    // Each track paces by its own anchor; the skew is the difference of
    // their wall-clock mappings at equal media time. Both clocks run at the
    // file's rate, so the skew is constant for the session.
    std::lock_guard<std::mutex> lock(mutex_);
    if (audio_anchor_.wall == 0 || video_anchor_.wall == 0)
        return 0;
    return (audio_anchor_.wall - audio_anchor_.media) -
           (video_anchor_.wall - video_anchor_.media);
}

void Publisher::reset_timeline() {
    // Each connection starts fresh, with its own sequence headers, as the
    // reference publisher resets on every reconnect.
    epoch_ = steady_ms();
    audio_anchor_ = video_anchor_ = Anchor{};
    avc_config_.clear();
    aac_config_.clear();
    metadata_.clear();
    sent_keyframe_ = false;
    keyframe_seen_ = false;
    avc_header_lost_ = false;
    awaiting_video_since_ = 0;
    last_video_dts_ = INT64_MIN;
    last_sent_video_ts_ = last_sent_audio_ts_ = 0;
    audio_publishable_ = true;
    warned_no_config_ = false;
    warned_hold_ = false;
}

void Publisher::clear_queues() {
    frames_dropped_.fetch_add(audio_queue_.size() + video_queue_.size(), std::memory_order_relaxed);
    audio_queue_.clear();
    video_queue_.clear();
    queued_bytes_ = 0;
}

void Publisher::attach(std::shared_ptr<Client> client) {
    {
        std::lock_guard<std::mutex> lock(mutex_);
        client_.swap(client); // The previous one is released outside the lock.
        reset_timeline();
        clear_queues();
        metadata_queue_.clear();
        generation_++;
    }
    feed_cv_.notify_all();
    sender_cv_.notify_all();
}

void Publisher::detach() {
    std::shared_ptr<Client> released; // Destroyed outside the lock.
    {
        std::lock_guard<std::mutex> lock(mutex_);
        client_.swap(released);
        clear_queues();
        metadata_queue_.clear();
        generation_++;
    }
    feed_cv_.notify_all();
    sender_cv_.notify_all();
}

void Publisher::on_discontinuity() {
    // A jump in the source only re-anchors the timelines and drops the stale
    // frames: the decoder on the server keeps its state, so the gates, the
    // sequence headers and the metadata stay armed; the reference resets
    // them only on reconnect, and a re-sent dimensionless metadata mid-stream
    // can make the server commit the livestream to audio-only.
    //
    // A restarting source flags a discontinuity on packet after packet; every
    // re-anchor would bump the generation and clear the queues under the
    // sender's feet, and the stream would fall silent exactly when it is
    // needed most (Telegram's server drops a publisher silent for 10s).
    // One re-anchor per storm: the anchors are already fresh, later jumps
    // within the window carry no new information.
    {
        std::lock_guard<std::mutex> lock(mutex_);
        if (client_ == nullptr)
            return;
        const int64_t now = steady_ms();
        if (now - last_discontinuity_ms_ < 2000)
            return;
        last_discontinuity_ms_ = now;
        audio_anchor_ = video_anchor_ = Anchor{};
        // A sequence header that never left is not part of the decoder state
        // yet. The next frames bring it again: without it the server gets
        // video it can not decode, and keeps the audio only.
        for (const Frame &frame : video_queue_) {
            if (frame.sequence_header) {
                avc_header_lost_ = true;
                sent_keyframe_ = false;
            }
        }
        for (const Frame &frame : audio_queue_) {
            if (frame.sequence_header)
                aac_config_.clear();
        }
        clear_queues();
        last_video_dts_ = INT64_MIN;
        generation_++;
    }
    feed_cv_.notify_all();
    sender_cv_.notify_all();
    flush_warnings();
}

int64_t Publisher::backlog_ms() {
    // How far the oldest queued frame is PAST its send time: a healthy
    // stream keeps this near zero (the sender drains frames as they come
    // due); a connection that cannot drain the feed grows it without
    // bound. The queued span itself says nothing: healthy playback always
    // holds about a look-ahead of media.
    std::lock_guard<std::mutex> lock(mutex_);
    const int64_t now = steady_ms();
    int64_t oldest = INT64_MAX;
    if (!audio_queue_.empty())
        oldest = std::min(oldest, audio_queue_.front().due);
    if (!video_queue_.empty())
        oldest = std::min(oldest, video_queue_.front().due);
    if (oldest == INT64_MAX)
        return 0;
    return std::max<int64_t>(0, now - oldest);
}

int64_t Publisher::anchor_due(bool video, int64_t media_ms) {
    // Each track is paced by the clock of its source, anchored to the wall
    // clock from its first frame, as the reference implementation does.
    // Returns the ABSOLUTE wall clock time at which the frame is due; the
    // message timestamp it carries is relative to the connection epoch.
    //
    // Re-anchoring happens when the media falls BEHIND the wall clock by
    // more than max_drift_ms (a pause or a gap; the case the reference
    // handles). A source that runs AHEAD of the wall clock (a live stream's
    // backfill bursts, which the reference's file player never produces)
    // keeps its future dues instead: the pacer holds the frames and the
    // look-ahead throttle slows the feeder, so the stream stays at real time
    // and the timestamps never burst or repeat. The throttle also bounds how
    // far ahead that can be: anything beyond it is not a burst but another
    // timeline, and waiting for it would silence the stream for good.
    Anchor &anchor = video ? video_anchor_ : audio_anchor_;
    const Anchor &other = video ? audio_anchor_ : video_anchor_;
    const std::deque<Frame> &queue = video ? video_queue_ : audio_queue_;
    const int64_t now = steady_ms();
    const int64_t earliest = now - static_cast<int64_t>(options_.max_drift_ms);
    const int64_t latest = now + static_cast<int64_t>(options_.lookahead_ms) + MAX_SILENCE_MS;

    // The source carries one clock: a track that has to anchor (again) takes
    // the mapping of the other one wherever that still holds, so the
    // cross-track offsets stay faithful to the source instead of depending
    // on which frame arrived first.
    for (const Anchor *candidate : {static_cast<const Anchor *>(&anchor), &other}) {
        if (candidate->wall == 0)
            continue;
        const int64_t due = candidate->wall + (media_ms - candidate->media);
        if (due >= earliest && due <= latest) {
            anchor = *candidate;
            return due;
        }
    }
    anchor.wall = queue.empty() ? now : std::max(now, queue.back().due + 1);
    anchor.media = media_ms;
    return anchor.wall;
}

uint32_t Publisher::stream_timestamp(int64_t due) const {
    return static_cast<uint32_t>(std::max<int64_t>(0, due - epoch_));
}

void Publisher::warn_aspect(int width, int height) {
    // How much further one side is pulled than the other. A few percent go
    // unnoticed, and an even width can not always be exact: 854x480 is 16:9.
    const double ratio = (16.0 / 9.0) * height / width;
    const int percent = static_cast<int>(std::lround((std::max(ratio, 1.0 / ratio) - 1.0) * 100.0));
    const std::string size = std::to_string(width) + "x" + std::to_string(height);
    if (percent <= 2 || size == warned_aspect_)
        return;
    warned_aspect_ = size;
    warn("The " + size + " video will look " + std::to_string(percent) + "% too " +
         (ratio > 1.0 ? "wide" : "tall") +
         ": Telegram stretches livestreams to 16:9. To keep its shape, add black bars with this "
         "ffmpeg filter: -vf \"scale=1280:720:force_original_aspect_ratio=decrease,"
         "pad=1280:720:(ow-iw)/2:(oh-ih)/2\"");
}

void Publisher::queue_metadata(std::string metadata) {
    // Sent by the sender like everything else: a feeder that writes to a
    // stalled connection would hold the publisher lock for as long.
    metadata_queue_.push_back(std::move(metadata));
    frames_sent_.fetch_add(1, std::memory_order_relaxed);
    sender_cv_.notify_all();
}

void Publisher::enqueue(std::deque<Frame> &queue, Frame &&frame) {
    const bool next = queue.empty();
    queued_bytes_ += cost(frame);
    queue.push_back(std::move(frame));
    if (next)
        sender_cv_.notify_all();
}

void Publisher::feed_audio(int64_t pts_ms, std::string_view asc, std::string_view raw) {
    struct WarningFlush {
        Publisher *self;
        ~WarningFlush() { self->flush_warnings(); }
    } flush_on_exit{this};
    {
        std::unique_lock<std::mutex> lock(mutex_);
        if (client_ == nullptr || client_->is_closed() || stopping_) {
            frames_dropped_.fetch_add(1, std::memory_order_relaxed);
            return;
        }
        if (raw.size() > MAX_FRAME || asc.size() > MAX_FRAME) {
            frames_dropped_.fetch_add(1, std::memory_order_relaxed);
            return;
        }

        // The server sizes the livestream from the onMetaData and waits only
        // briefly for the first keyframe; a dimensionless metadata sent too early
        // can make it commit to audio-only and discard the video that follows.
        // So audio holds for the first keyframe WITH a configuration record (a
        // source joined mid-GOP inter frame is not enough), up to wait_video_ms,
        // long enough to cover a live GOP.
        if (metadata_.empty()) {
            bool hold_for_video = options_.expect_video && !keyframe_seen_;
            if (hold_for_video) {
                if (awaiting_video_since_ == 0)
                    awaiting_video_since_ = steady_ms();
                if (steady_ms() - awaiting_video_since_ <
                    static_cast<int64_t>(options_.wait_video_ms)) {
                    frames_dropped_.fetch_add(1, std::memory_order_relaxed);
                    return;
                }
                if (!warned_hold_) {
                    warned_hold_ = true;
                    warn("No video keyframe with its parameter sets within wait_video_ms: "
                         "starting audio-only, and the server may not pick video up later");
                }
            }
            metadata_ = flv::metadata(-1, -1, true, true);
            queue_metadata(metadata_);
        }

        // Audio the server cannot carry must not silently ride the stream: an
        // AudioSpecificConfig that does not parse (explicit sampling frequency,
        // program config element channels) is dropped with a warning, exactly as
        // the reference drops non-AAC audio; the stream continues without it.
        if (asc != aac_config_) {
            int object_type = 0, frequency_index = 0, channels = 0;
            try {
                flv::parse_audio_specific_config(asc, object_type, frequency_index, channels);
                audio_publishable_ = true;
            } catch (const std::exception &error) {
                audio_publishable_ = false;
                warn(std::string("Dropping audio the server will not accept: ") + error.what());
            }
        }
        if (!audio_publishable_) {
            aac_config_ = std::string(asc); // Remember, to not re-warn per frame.
            frames_dropped_.fetch_add(1, std::memory_order_relaxed);
            return;
        }

        const int64_t due = anchor_due(/*video=*/false, pts_ms);
        const uint32_t timestamp = stream_timestamp(due);

        if (asc != aac_config_) {
            Frame header;
            header.due = due;
            header.timestamp = timestamp;
            header.body = flv::aac_sequence_header(asc);
            header.sequence_header = true;
            enqueue(audio_queue_, std::move(header));
            aac_config_ = std::string(asc);
        }
        Frame frame;
        frame.due = due;
        frame.timestamp = timestamp;
        frame.body = flv::aac_frame(raw);
        enqueue(audio_queue_, std::move(frame));
        throttle_locked(lock);
    }
}

void Publisher::feed_video(int64_t dts_ms, int64_t pts_ms, std::string_view annexb, bool keyframe,
                           std::string_view avcc_config) {
    struct WarningFlush {
        Publisher *self;
        ~WarningFlush() { self->flush_warnings(); }
    } flush_on_exit{this};
    {
        std::unique_lock<std::mutex> lock(mutex_);
        if (client_ == nullptr || client_->is_closed() || stopping_) {
            frames_dropped_.fetch_add(1, std::memory_order_relaxed);
            return;
        }
        if (annexb.size() > MAX_FRAME || avcc_config.size() > MAX_FRAME) {
            // What follows refers to it: video resumes at a keyframe.
            sent_keyframe_ = false;
            frames_dropped_.fetch_add(1, std::memory_order_relaxed);
            return;
        }

        if (keyframe) {
            // The sequence header (and the metadata, once the dimensions are
            // known) ride the first keyframe that carries a configuration record.
            if (!avcc_config.empty() && avcc_config != avc_config_) {
                avc_config_ = std::string(avcc_config);
                int width = 0, height = 0;
                const bool dims_ok = h264::avcc_dimensions(avcc_config, width, height);
                // Unparseable dimensions must not ride the metadata as 0x0: the
                // server sizes the livestream from them.
                std::string dims_metadata =
                    flv::metadata(dims_ok ? width : -1, dims_ok ? height : -1, true, true);
                if (dims_metadata != metadata_) {
                    metadata_ = dims_metadata;
                    queue_metadata(metadata_);
                }
                if (dims_ok)
                    warn_aspect(width, height);
                avc_header_lost_ = true;
            }
            if (avc_header_lost_ && !avc_config_.empty()) {
                // The sequence header itself precedes the keyframe on the stream,
                // as its own paced video message with the same wall-derived
                // timestamp as the frames. The source's raw media timestamps (a
                // live DVR timeline can be tens of hours) must never leak onto
                // the stream: the server drops video that far ahead of audio.
                avc_header_lost_ = false;
                Frame header;
                header.due = anchor_due(/*video=*/true, dts_ms);
                header.timestamp = stream_timestamp(header.due);
                header.body = flv::avc_sequence_header(avc_config_);
                header.sequence_header = true;
                enqueue(video_queue_, std::move(header));
            }
            if (avc_config_.empty()) {
                // Without the parameter sets no decoder can start, so video stays
                // gated forever: warn rather than drop silently.
                if (!warned_no_config_) {
                    warned_no_config_ = true;
                    warn("The stream's keyframes carry no SPS/PPS parameter sets: video cannot "
                         "start on the server; re-mux with in-band parameter sets (as MPEG-TS "
                         "and MKV carry them)");
                }
                frames_dropped_.fetch_add(1, std::memory_order_relaxed);
                return;
            }
            sent_keyframe_ = true;
            keyframe_seen_ = true; // The audio hold ends: dimensions are known.
        }
        if (!sent_keyframe_) {
            frames_dropped_.fetch_add(1, std::memory_order_relaxed);
            return;
        }

        // Decoding timestamps must not go backwards on the stream. A step back
        // beyond any drift is a new timeline instead: holding the old clock
        // until the source reaches it again would present every frame of it at
        // a wrong time, and the server drops such video but not the audio.
        int64_t dts = dts_ms;
        if (last_video_dts_ != INT64_MIN &&
            dts_ms >= last_video_dts_ - static_cast<int64_t>(options_.max_drift_ms)) {
            dts = std::max(dts_ms, last_video_dts_);
        }
        last_video_dts_ = dts;
        const int64_t due = anchor_due(/*video=*/true, dts);
        // The composition time is the presentation timestamp minus the decoding
        // one; it is signed (a deeper reordering than expected is allowed).
        int64_t composition = pts_ms - dts;
        Frame frame;
        frame.due = due;
        frame.timestamp = stream_timestamp(due);
        frame.body = std::string(annexb); // Wrapped by the fused sender path.
        frame.keyframe = keyframe;
        frame.composition_time = static_cast<uint32_t>(composition & 0xFFFFFF);
        enqueue(video_queue_, std::move(frame));
        throttle_locked(lock);
    }
}

void Publisher::throttle_locked(std::unique_lock<std::mutex> &lock) {
    if (client_ == nullptr || stopping_)
        return;
    const uint64_t generation = generation_;
    const int64_t full = static_cast<int64_t>(options_.lookahead_ms);
    int64_t limit = full;
    while (running_.load(std::memory_order_acquire)) {
        if (client_ == nullptr || client_->is_closed() || stopping_ || generation != generation_) {
            return;
        }
        // The wait is exact: only time brings the queues back within the
        // look-ahead. The bound is for a connection that closes meanwhile.
        const int64_t now = steady_ms();
        int64_t ahead = 0;
        for (const auto *queue : {&audio_queue_, &video_queue_}) {
            if (!queue->empty())
                ahead = std::max(ahead, queue->back().due - now);
        }
        if (queued_bytes_ > MAX_QUEUED) {
            feed_cv_.wait_for(lock, std::chrono::milliseconds(10));
            continue;
        }
        if (ahead <= limit)
            return;
        // Once full, a quarter has to drain first: refilling in bursts spares
        // a wakeup per frame, each at the very moment the sender wakes too.
        limit = full * 3 / 4;
        feed_cv_.wait_for(lock, std::chrono::milliseconds(std::min<int64_t>(ahead - limit, 100)));
    }
}

void Publisher::run_sender() {
    std::unique_lock<std::mutex> lock(mutex_);
    while (!stopping_) {
        // Everything about the next message is decided in one step under the
        // lock: what it is, the connection it goes to, and its timestamp.
        std::string metadata;
        Frame frame;
        bool is_metadata = false, is_video = false;
        if (client_ == nullptr || client_->is_closed()) {
            sender_cv_.wait(lock); // Until the next attach.
            continue;
        }
        if (!metadata_queue_.empty()) {
            is_metadata = true;
            metadata = std::move(metadata_queue_.front());
            metadata_queue_.pop_front();
        } else if (!audio_queue_.empty() || !video_queue_.empty()) {
            is_video =
                !video_queue_.empty() &&
                (audio_queue_.empty() || video_queue_.front().due <= audio_queue_.front().due);
            auto &queue = is_video ? video_queue_ : audio_queue_;
            const int64_t wait_ms = queue.front().due - steady_ms();
            if (wait_ms > 0) {
                sender_cv_.wait_for(lock, std::chrono::milliseconds(wait_ms));
                continue;
            }
            frame = std::move(queue.front());
            queue.pop_front();
            queued_bytes_ -= cost(frame);
            // The stream timestamps must never go backwards or repeat; a
            // decoder drops the track otherwise (the reference clamps its
            // video dts for the same reason). Clamp per track.
            uint32_t &last = is_video ? last_sent_video_ts_ : last_sent_audio_ts_;
            if (frame.timestamp <= last)
                frame.timestamp = last + 1;
            last = frame.timestamp;
        } else {
            sender_cv_.wait(lock);
            continue;
        }

        // Sent outside the lock: TCP backpressure must not stall the feeder.
        // The reference keeps the connection alive for the whole send.
        std::shared_ptr<Client> client = client_;
        sending_ = true;
        lock.unlock();
        bool sent = true;
        // The time spent inside the send is time the kernel could not drain
        // the socket: the most direct slow-connection measure there is.
        const int64_t send_started = steady_ms();
        try {
            if (is_metadata) {
                client->send_metadata(metadata);
            } else if (is_video && frame.sequence_header) {
                client->send_video(frame.timestamp, frame.body);
            } else if (is_video) {
                client->send_video_annexb(frame.timestamp, frame.keyframe, frame.body,
                                          frame.composition_time);
            } else {
                client->send_audio(frame.timestamp, frame.body);
            }
        } catch (const std::exception &) {
            sent = false;
        }
        send_blocked_ms_.fetch_add(steady_ms() - send_started, std::memory_order_relaxed);
        if (sent && !is_metadata) {
            frames_sent_.fetch_add(1, std::memory_order_relaxed);
            if (is_video)
                video_frames_sent_.fetch_add(1, std::memory_order_relaxed);
            bytes_sent_.fetch_add(frame.body.size(), std::memory_order_relaxed);
        }

        lock.lock();
        sending_ = false;
        if (!sent && client_ == client) {
            // The connection dropped: park until the next attach. A newer
            // connection attached meanwhile is none of this failure's concern.
            client_.reset();
            clear_queues();
            metadata_queue_.clear();
            generation_++;
            feed_cv_.notify_all();
        } else if (audio_queue_.empty() && video_queue_.empty() && metadata_queue_.empty()) {
            feed_cv_.notify_all(); // A drain may wait for this.
        }
        if (client.use_count() == 1) {
            // The last reference: closing it takes no lock of ours.
            lock.unlock();
            client.reset();
            lock.lock();
        }
    }
}

} // namespace tgrtmp
