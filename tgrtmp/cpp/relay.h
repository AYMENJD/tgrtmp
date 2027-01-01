// The Player's side of the feed: it stands between a Source and a Publisher
// and joins whatever plays (files, loop passes, pauses, live sources) into
// one stream timeline, while it keeps the position of the source for display.
//
// It runs in the feeding thread; the getters are safe from any thread.

#pragma once

#include <algorithm>
#include <cstdint>
#include <memory>
#include <mutex>
#include <string>
#include <string_view>

#include "publisher.h"
#include "sink.h"

namespace tgrtmp {

class Relay : public FrameSink {
  public:
    explicit Relay(Publisher &publisher) : publisher_(publisher) {}

    // The next frame starts another medium (or another pass of this one): it
    // continues one millisecond past the highest timestamp fed so far,
    // wherever its own timeline starts. Until it has a picture of its own,
    // the last one of the medium before is what hold() shows.
    void begin_pass() {
        std::lock_guard<std::mutex> lock(mutex_);
        rebase_ = true;
        saw_media_ = false;
        have_position_ = false;
    }

    // The position measures from the next frame on.
    void reset_position() {
        std::lock_guard<std::mutex> lock(mutex_);
        have_position_ = false;
    }

    // Muted audio is dropped, but still moves the timeline.
    void set_muted(bool muted) {
        std::lock_guard<std::mutex> lock(mutex_);
        muted_ = muted;
    }

    // Repeats the last keyframe `interval_ms` further on, so a pause shows a
    // still picture. False before the first keyframe.
    bool hold(int64_t interval_ms) {
        std::shared_ptr<const Keyframe> keyframe;
        int64_t at = 0;
        {
            std::lock_guard<std::mutex> lock(mutex_);
            if (!keyframe_)
                return false;
            keyframe = keyframe_;
            // The source resumes behind the stills it was held with: both of
            // its tracks move along, so what they are to each other stays.
            offset_ += interval_ms;
            last_video_ += interval_ms;
            last_out_ = std::max(last_out_ + interval_ms, last_video_);
            at = last_video_;
        }
        publisher_.feed_video(at, at, keyframe->annexb, true, keyframe->config);
        return true;
    }

    // Milliseconds of the source since its first frame.
    int64_t position_ms() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return have_position_ ? last_in_ - first_in_ : 0;
    }

    // Whether the current pass produced a frame.
    bool saw_media() const {
        std::lock_guard<std::mutex> lock(mutex_);
        return saw_media_;
    }

    void on_video(int64_t dts_ms, int64_t pts_ms, std::string_view annexb, bool keyframe,
                  std::string_view avcc_config) override {
        std::shared_ptr<const Keyframe> still;
        if (keyframe && !avcc_config.empty()) {
            still = std::make_shared<const Keyframe>(
                Keyframe{std::string(annexb), std::string(avcc_config)});
        }
        int64_t offset = 0;
        {
            std::lock_guard<std::mutex> lock(mutex_);
            offset = place(dts_ms);
            last_in_ = dts_ms;
            last_video_ = dts_ms + offset;
            if (still)
                keyframe_.swap(still);
        }
        publisher_.feed_video(dts_ms + offset, pts_ms + offset, annexb, keyframe, avcc_config);
    }

    void on_audio(int64_t pts_ms, std::string_view asc, std::string_view raw) override {
        int64_t offset = 0;
        {
            std::lock_guard<std::mutex> lock(mutex_);
            offset = place(pts_ms);
            last_in_ = std::max(last_in_, pts_ms);
            if (muted_)
                return;
        }
        publisher_.feed_audio(pts_ms + offset, asc, raw);
    }

    void on_jump() override {
        {
            std::lock_guard<std::mutex> lock(mutex_);
            jumped_ = true;
            have_position_ = false;
        }
        publisher_.on_discontinuity();
    }

    void on_has_video() override { publisher_.on_has_video(); }
    void on_warn(std::string_view message) override { publisher_.on_warn(message); }

  private:
    struct Keyframe {
        std::string annexb, config;
    };

    // Places a source timestamp on the stream timeline: returns the offset
    // between the two and remembers how far the stream has come.
    int64_t place(int64_t in) {
        if (rebase_ && have_out_)
            offset_ = last_out_ + 1 - in;
        rebase_ = false;
        const int64_t out = in + offset_;
        last_out_ = have_out_ && !jumped_ ? std::max(last_out_, out) : out;
        have_out_ = true;
        jumped_ = false;
        saw_media_ = true;
        if (!have_position_) {
            have_position_ = true;
            first_in_ = last_in_ = in;
        }
        return offset_;
    }

    Publisher &publisher_;
    mutable std::mutex mutex_;
    int64_t offset_ = 0;
    int64_t last_out_ = 0;   // The highest timestamp fed, stills included.
    int64_t last_video_ = 0; // The last one of the video.
    bool have_out_ = false, rebase_ = false, jumped_ = false;
    int64_t first_in_ = 0, last_in_ = 0;
    bool have_position_ = false;
    bool saw_media_ = false;
    bool muted_ = false;
    std::shared_ptr<const Keyframe> keyframe_;
};

} // namespace tgrtmp
