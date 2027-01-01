#include "demux_mp4.h"

#include <algorithm>
#include <cstring>
#include <stdexcept>

#include "h264.h"
#include "sink.h"

namespace tgrtmp {

namespace {

constexpr uint32_t operator""_box(char c) = delete;

constexpr uint32_t make_box_type(char a, char b, char c, char d) {
    return (static_cast<uint32_t>(static_cast<unsigned char>(a)) << 24) |
           (static_cast<uint32_t>(static_cast<unsigned char>(b)) << 16) |
           (static_cast<uint32_t>(static_cast<unsigned char>(c)) << 8) |
           static_cast<uint32_t>(static_cast<unsigned char>(d));
}

constexpr uint32_t kMoov = make_box_type('m', 'o', 'o', 'v');
constexpr uint32_t kMoof = make_box_type('m', 'o', 'o', 'f');
constexpr uint32_t kMdat = make_box_type('m', 'd', 'a', 't');
constexpr uint32_t kTrak = make_box_type('t', 'r', 'a', 'k');
constexpr uint32_t kMdia = make_box_type('m', 'd', 'i', 'a');
constexpr uint32_t kMinf = make_box_type('m', 'i', 'n', 'f');
constexpr uint32_t kMvex = make_box_type('m', 'v', 'e', 'x');
constexpr uint32_t kMdhd = make_box_type('m', 'd', 'h', 'd');
constexpr uint32_t kHdlr = make_box_type('h', 'd', 'l', 'r');
constexpr uint32_t kTkhd = make_box_type('t', 'k', 'h', 'd');
constexpr uint32_t kTrex = make_box_type('t', 'r', 'e', 'x');
constexpr uint32_t kTraf = make_box_type('t', 'r', 'a', 'f');
constexpr uint32_t kTfhd = make_box_type('t', 'f', 'h', 'd');
constexpr uint32_t kTrun = make_box_type('t', 'r', 'u', 'n');
constexpr uint32_t kStbl = make_box_type('s', 't', 'b', 'l');
constexpr uint32_t kStsd = make_box_type('s', 't', 's', 'd');
constexpr uint32_t kStts = make_box_type('s', 't', 't', 's');
constexpr uint32_t kCtts = make_box_type('c', 't', 't', 's');
constexpr uint32_t kStsc = make_box_type('s', 't', 's', 'c');
constexpr uint32_t kStco = make_box_type('s', 't', 'c', 'o');
constexpr uint32_t kCo64 = make_box_type('c', 'o', '6', '4');
constexpr uint32_t kStsz = make_box_type('s', 't', 's', 'z');
constexpr uint32_t kStss = make_box_type('s', 't', 's', 's');
constexpr uint32_t kAvc1 = make_box_type('a', 'v', 'c', '1');
constexpr uint32_t kAvc3 = make_box_type('a', 'v', 'c', '3');
constexpr uint32_t kAvcC = make_box_type('a', 'v', 'c', 'C');
constexpr uint32_t kMp4a = make_box_type('m', 'p', '4', 'a');
constexpr uint32_t kEsds = make_box_type('e', 's', 'd', 's');
constexpr uint32_t kWave = make_box_type('w', 'a', 'v', 'e');
constexpr uint32_t kHvc1 = make_box_type('h', 'v', 'c', '1');
constexpr uint32_t kHev1 = make_box_type('h', 'e', 'v', '1');

uint32_t rd32(std::string_view data, size_t offset) {
    if (offset > data.size() || data.size() - offset < 4)
        throw std::runtime_error("Truncated MP4 box");
    return (static_cast<uint32_t>(static_cast<unsigned char>(data[offset])) << 24) |
           (static_cast<uint32_t>(static_cast<unsigned char>(data[offset + 1])) << 16) |
           (static_cast<uint32_t>(static_cast<unsigned char>(data[offset + 2])) << 8) |
           static_cast<uint32_t>(static_cast<unsigned char>(data[offset + 3]));
}

uint64_t rd64(std::string_view data, size_t offset) {
    return (static_cast<uint64_t>(rd32(data, offset)) << 32) | rd32(data, offset + 4);
}

// A few bytes can declare billions of samples, and an index is buffered
// whole: these bound what a hostile file may take, far above real ones.
constexpr size_t MAX_SAMPLES = size_t(1) << 23;          // A day of video and audio.
constexpr size_t MAX_UNIFORM_SAMPLES = size_t(1) << 22;  // Of a constant size.
constexpr size_t MAX_FRAGMENT_SAMPLES = size_t(1) << 20; // Awaiting their mdat.
constexpr size_t MAX_OVERTAKEN = size_t(1) << 16;        // Resorted by a fragment.
constexpr size_t MAX_TRACKS = 1024;
constexpr uint64_t MAX_INDEX = 128 * 1024 * 1024; // A moov or a moof.

int32_t rds32(std::string_view data, size_t offset) {
    return static_cast<int32_t>(rd32(data, offset));
}

// Reads one full box header at `offset`; returns false if more data is
// needed. `size` includes the header.
bool read_box_header(std::string_view data, size_t offset, uint64_t &size, uint32_t &type,
                     size_t &header) {
    if (data.size() - offset < 8)
        return false;
    size = rd32(data, offset);
    type = rd32(data, offset + 4);
    header = 8;
    if (size == 1) {
        if (data.size() - offset < 16)
            return false;
        size = rd64(data, offset + 8);
        header = 16;
    } else if (size == 0) {
        size = data.size() - offset; // To the end of this data.
    }
    return size >= header;
}

// The seconds first: a corrupt duration must not overflow the product.
int64_t to_ms(int64_t ticks, int64_t timescale) {
    constexpr int64_t limit = int64_t(1) << 50;
    return std::clamp(ticks / timescale, -limit, limit) * 1000 +
           ticks % timescale * 1000 / timescale;
}

size_t descriptor_length(std::string_view data, size_t &offset) {
    size_t length = 0;
    while (offset < data.size()) {
        unsigned char byte = static_cast<unsigned char>(data[offset++]);
        length = (length << 7) | (byte & 0x7F);
        if (!(byte & 0x80))
            break;
    }
    return length;
}

} // namespace

void Mp4Demuxer::fail(const std::string &message) { throw std::runtime_error(message); }

void Mp4Demuxer::feed(std::string_view data, const DemuxSink &sink) {
    buffer_.append(data);
    process(sink);
}

void Mp4Demuxer::prime(std::string_view moov_box, const DemuxSink &sink) {
    if (!moov_parsed_) {
        uint64_t size = 0;
        uint32_t type = 0;
        size_t header = 0;
        if (!read_box_header(moov_box, 0, size, type, header) || type != kMoov)
            fail("The primed tail is not a moov box");
        primed_ = true;
        parse_moov(moov_box.substr(header), sink);
    }

    // The caller replays the media from offset 0 through feed_at().
    buffer_.clear();
    at_offset_ = 0;
    at_set_ = false;
}

void Mp4Demuxer::feed_at(std::string_view data, uint64_t offset, const DemuxSink &sink) {
    if (!moov_parsed_)
        fail("The MP4 demuxer was fed media before its sample table was primed");

    // The windows must tile the file: a sample may straddle feeds, so the
    // straddling bytes stay buffered here until the next window completes
    // them; the same continuity the mdat streaming path keeps.
    if (!at_set_) {
        at_offset_ = offset;
        at_set_ = true;
    } else if (offset != at_offset_ + buffer_.size()) {
        fail("The offset feeds of a primed MP4 are not contiguous (got " +
             std::to_string(offset) + ", expected " + std::to_string(at_offset_ + buffer_.size()) +
             ")");
    }

    buffer_.append(data);

    size_t covered = emit_from_mdat(buffer_, at_offset_, sink);

    if (covered > 0) {
        buffer_.erase(0, covered);
        at_offset_ += covered;
    }
}

void Mp4Demuxer::finish(const DemuxSink &) {
    // Samples are only emitted with their bytes in hand; nothing to flush.
}

void Mp4Demuxer::process(const DemuxSink &sink) {
    // Continue an mdat that spans feeds first: its bytes stream through, but
    // never past the first sample that is not complete yet; a sample may
    // straddle feeds, so the window stops where it starts.
    while (mdat_open_) {
        size_t available = static_cast<size_t>(std::min<uint64_t>(buffer_.size(), mdat_remaining_));
        if (available == 0)
            return;
        size_t covered =
            emit_from_mdat(std::string_view(buffer_).substr(0, available), mdat_position_, sink);
        if (covered > 0) {
            buffer_.erase(0, covered);
            position_ += covered;
            mdat_position_ += covered;
            mdat_remaining_ -= covered;
        }
        if (mdat_remaining_ == 0) {
            mdat_open_ = false;
            prev_fragment_end_ = last_emitted_end_;
        } else {
            return; // Need the next feed (or the next sample's bytes).
        }
    }

    if (skip_ > 0) {
        const size_t skipped = static_cast<size_t>(std::min<uint64_t>(buffer_.size(), skip_));
        buffer_.erase(0, skipped);
        position_ += skipped;
        skip_ -= skipped;
    }

    size_t offset = 0;
    while (true) {
        std::string_view view(buffer_);
        if (view.size() - offset < 8)
            break;
        uint64_t size = 0;
        uint32_t type = 0;
        size_t header = 0;
        if (!read_box_header(view, offset, size, type, header))
            break;

        if (view.size() - offset < size) {
            // moov/moof are small; wait for them whole. mdat (potentially the
            // rest of the file) streams through.
            if (type == kMdat) {
                mdat_open_ = true;
                mdat_remaining_ = size - header;
                mdat_position_ = position_ + offset + header;
                // Re-enter through the mdat streaming path, consuming what we
                // have of this box right now, the header included.
                buffer_.erase(0, offset + header);
                position_ += offset + header;
                process(sink);
                return;
            }
            if (type != kMoov && type != kMoof) {
                skip_ = size - (view.size() - offset);
                offset = view.size();
            } else if (size > MAX_INDEX) {
                fail("Corrupt MP4 index");
            }
            break;
        }

        std::string_view box = view.substr(offset, static_cast<size_t>(size));
        if (type == kMoov) {
            moov_end_ = position_ + offset + size;
            parse_moov(box.substr(header), sink);
        } else if (type == kMoof) {
            // The default fragment base (default-base-is-moof) is the moof
            // box start, header included (ISO 14496-12 §8.8.7).
            parse_moof(box.substr(header), position_ + offset, sink);
        } else if (type == kMdat) {
            emit_from_mdat(box.substr(header), position_ + offset + header, sink);
            prev_fragment_end_ = last_emitted_end_;
        }
        // ftyp/styp/free/skip/prft/sidx/emsg/etc: skipped.
        offset += static_cast<size_t>(size);
    }
    buffer_.erase(0, offset);
    position_ += offset;
}

void Mp4Demuxer::parse_moov(std::string_view box, const DemuxSink &) {
    if (moov_parsed_)
        return;
    moov_parsed_ = true;

    struct Level {
        std::string_view data;
        size_t offset = 0;
    };
    std::vector<Level> stack;
    stack.push_back({box, 0});
    while (!stack.empty()) {
        Level &level = stack.back();
        if (level.data.size() - level.offset < 8) {
            stack.pop_back();
            continue;
        }
        uint64_t size = 0;
        uint32_t type = 0;
        size_t header = 0;
        if (!read_box_header(level.data, level.offset, size, type, header) ||
            level.data.size() - level.offset < size) {
            fail("Corrupt MP4 box inside the moov");
        }
        std::string_view content =
            level.data.substr(level.offset + header, static_cast<size_t>(size) - header);
        level.offset += static_cast<size_t>(size);

        switch (type) {
        case kTrak:
            if (tracks_.size() >= MAX_TRACKS)
                fail("Corrupt MP4 index");
            tracks_.emplace_back();
            stack.push_back({content, 0});
            break;
        case kMdia:
        case kMinf:
            stack.push_back({content, 0});
            break;
        case kMvex:
            fragmented_ = true;
            break;
        case kMdhd:
            if (!tracks_.empty()) {
                tracks_.back().timescale =
                    rd32(content, 0) >> 24 == 1 ? rd32(content, 20) : rd32(content, 12);
            }
            break;
        case kHdlr:
            if (!tracks_.empty()) {
                // QuickTime has a second one for the data, which says nothing here.
                const uint32_t handler = rd32(content, 8);
                if (handler == make_box_type('v', 'i', 'd', 'e'))
                    tracks_.back().video = true;
                else if (handler == make_box_type('s', 'o', 'u', 'n'))
                    tracks_.back().sound = true;
            }
            break;
        case kTkhd:
            if (!tracks_.empty()) {
                // version/flags(4) then v0: times(4+4), v1: times(8+8),
                // and only then the track id.
                tracks_.back().id =
                    static_cast<int>(rd32(content, rd32(content, 0) >> 24 == 1 ? 20 : 12));
            }
            break;
        case kTrex:
            if (!tracks_.empty()) {
                int id = static_cast<int>(rd32(content, 4));
                for (Track &track : tracks_) {
                    if (track.id != id)
                        continue;
                    track.default_duration = rd32(content, 12);
                    track.default_size = rd32(content, 16);
                    track.default_flags = rd32(content, 20);
                }
            }
            break;
        case kStsd:
            if (!tracks_.empty())
                parse_stsd(tracks_.back(), content);
            break;
        case kStbl:
            if (!tracks_.empty())
                parse_stbl(content);
            break;
        default:
            break;
        }
    }

    // A livestream has one picture and one sound: the first track of each that
    // can be published. A movie in two languages would play both at once.
    bool saw_video = false, has_video = false, has_audio = false;
    const Track *other_sound = nullptr;
    for (Track &track : tracks_) {
        bool &taken = track.video ? has_video : has_audio;
        saw_video = saw_video || track.video;
        if (!track.config.empty()) {
            if (taken)
                track.config.clear();
            taken = true;
        } else if (track.sound && other_sound == nullptr) {
            other_sound = &track;
        }
    }
    if (saw_video && !has_video) {
        fail("The MP4 file carries video but no H.264 track that Telegram's RTMP server "
             "accepts");
    }
    if (other_sound != nullptr && !has_audio && warner_) {
        warner_("The sound of the MP4 file (" + other_sound->codec +
                ") is not AAC: Telegram's RTMP server accepts AAC only, publishing "
                "continues without audio");
    }
    if (!has_video && !has_audio) {
        fail("The MP4 file carries no H.264/AAC track that Telegram's RTMP server accepts");
    }

    if (fragmented_) {
        pending_.clear(); // The fragments declare the samples.
    } else {
        // Progressive: the samples of every track, ordered by file offset.
        std::stable_sort(
            pending_.begin(), pending_.end(),
            [](const SampleOut &a, const SampleOut &b) { return a.offset < b.offset; });
        // A primed table describes media the caller will replay from its
        // start, so samples before the moov are expected here.
        if (!primed_ && !pending_.empty() && pending_.front().offset < moov_end_) {
            fail("The MP4 file keeps its moov after its media, which a live stream cannot read; "
                 "remux it first, e.g. with ffmpeg -i input -c copy -movflags +faststart out.mp4");
        }
    }
}

namespace {

struct Child {
    uint32_t type = 0;
    std::string_view body;
};

// The boxes of `entry` from `start` on, as long as they tile it; trailing
// padding is tolerated.
std::vector<Child> walk_children(std::string_view entry, size_t start) {
    std::vector<Child> children;
    size_t at = start;
    while (at + 8 <= entry.size()) {
        uint64_t size = 0;
        uint32_t type = 0;
        size_t header = 0;
        if (!read_box_header(entry, at, size, type, header))
            break;
        if (size < header || at + size > entry.size())
            break;
        children.push_back({type, entry.substr(at + header, static_cast<size_t>(size) - header)});
        at += static_cast<size_t>(size);
    }
    return children;
}

} // namespace

void Mp4Demuxer::parse_stsd(Track &track, std::string_view stsd) {
    if (stsd.size() < 8)
        return;
    size_t count = rd32(stsd, 4);
    size_t offset = 8;
    for (size_t i = 0; i < count && offset + 8 <= stsd.size(); ++i) {
        uint64_t size = 0;
        uint32_t format = 0;
        size_t header = 0;
        if (!read_box_header(stsd, offset, size, format, header))
            break;
        if (stsd.size() - offset < size)
            break;
        std::string_view entry = stsd.substr(offset + header, static_cast<size_t>(size) - header);

        if (track.codec.empty()) {
            for (int shift = 24; shift >= 0; shift -= 8) {
                const char letter = static_cast<char>((format >> shift) & 0xFF);
                track.codec += letter > ' ' && letter < 0x7F ? letter : '?';
            }
        }

        if (format == kAvc1 || format == kAvc3) {
            track.video = true;
            // The fixed fields before the child boxes differ between muxers
            // (the ISO layout ends at 74, QuickTime-flavoured files carry
            // extra version fields): try each plausible offset.
            for (size_t start : {size_t(78), size_t(74), size_t(82), size_t(32)}) {
                for (const Child &child : walk_children(entry, start)) {
                    if (child.type == kAvcC) {
                        track.config.assign(child.body);
                        // lengthSizeMinusOne lives in the record's 6th byte.
                        if (track.config.size() >= 6) {
                            track.length_size =
                                (static_cast<unsigned char>(track.config[4]) & 0x03) + 1;
                        }
                    }
                }
                if (!track.config.empty())
                    break;
            }
            if (track.config.empty()) {
                fail("The H.264 track of the MP4 file carries no avcC record");
            }
        } else if (format == kMp4a) {
            track.video = false;
            // QuickTime files have longer entries, by their version, and keep
            // the configuration one box deeper.
            const size_t version = entry.size() < 10 ? 0 : rd32(entry, 6) & 0xFFFF;
            const size_t first = version == 1 ? 44 : version == 2 ? 64 : 28;
            for (size_t start : {first, size_t(28), size_t(24), size_t(32), size_t(36)}) {
                for (const Child &child : walk_children(entry, start)) {
                    if (child.type == kEsds)
                        parse_esds(track, child.body);
                    if (child.type != kWave)
                        continue;
                    for (const Child &inner : walk_children(child.body, 0)) {
                        if (inner.type == kEsds)
                            parse_esds(track, inner.body);
                    }
                }
                if (!track.config.empty())
                    break;
            }
        } else if (format == kHvc1 || format == kHev1) {
            fail("The MP4 file carries H.265/HEVC video, which Telegram's RTMP server does not "
                 "accept; please use an H.264 stream");
        }
        offset += static_cast<size_t>(size);
    }
}

void Mp4Demuxer::parse_esds(Track &track, std::string_view esds) {
    // version/flags(4), then the descriptor chain (ISO 14496-1). The
    // DecoderSpecificInfo that carries the AudioSpecificConfig is a child
    // of the DecoderConfigDescriptor, which is a child of the ES descriptor.
    if (esds.size() < 4)
        return;
    size_t offset = 4;
    while (offset < esds.size()) {
        unsigned char tag = static_cast<unsigned char>(esds[offset++]);
        size_t length = descriptor_length(esds, offset);
        size_t end = std::min(offset + length, esds.size());
        switch (tag) {
        case 0x03: { // ES_Descriptor: ES_ID(2) + flags(1), children follow.
            if (offset + 3 > end)
                return;
            offset += 2;
            unsigned char flags = static_cast<unsigned char>(esds[offset]);
            offset += 1;
            if (flags & 0x80)
                offset += 2; // streamDependenceFlag.
            if (flags & 0x40)
                offset += 2; // URL_Flag (approximate: 1+1).
            if (flags & 0x20)
                offset += 2; // OCRstreamFlag.
            break;
        }
        case 0x04: { // DecoderConfigDescriptor: 13 fixed bytes, then
                     // its children (the DecoderSpecificInfo).
            if (offset + 13 > end)
                return;
            unsigned char object_type = static_cast<unsigned char>(esds[offset]);
            if (object_type != 0x40 && object_type != 0x66 && object_type != 0x67 &&
                object_type != 0x68) {
                // Not AAC: the track stays without a configuration.
                track.codec = object_type == 0x69 || object_type == 0x6B
                                  ? "MP3"
                                  : "object type " + std::to_string(object_type);
                return;
            }
            offset += 13;
            break;
        }
        case 0x05: { // DecoderSpecificInfo: the AudioSpecificConfig.
            track.config.assign(esds.substr(offset, end - offset));
            return;
        }
        default:
            offset = end; // SLConfigDescriptor and friends: skipped.
            break;
        }
    }
}

void Mp4Demuxer::parse_stbl(std::string_view stbl) {
    Track &track = tracks_.back();
    const uint16_t track_index = static_cast<uint16_t>(tracks_.size() - 1);
    struct Entry2 {
        uint32_t a, b;
    };
    std::vector<Entry2> stts, ctts, stsc;
    std::vector<uint64_t> chunk_offsets;
    std::vector<uint32_t> sizes;
    uint32_t uniform_size = 0; // Every sample has it, when set.
    size_t sample_count = 0;
    std::vector<uint32_t> sync;

    struct Level {
        std::string_view data;
        size_t offset = 0;
    };
    std::vector<Level> stack;
    stack.push_back({stbl, 0});
    while (!stack.empty()) {
        Level &level = stack.back();
        if (level.data.size() - level.offset < 8) {
            stack.pop_back();
            continue;
        }
        uint64_t size = 0;
        uint32_t type = 0;
        size_t header = 0;
        if (!read_box_header(level.data, level.offset, size, type, header) ||
            level.data.size() - level.offset < size) {
            stack.pop_back();
            continue;
        }
        std::string_view content =
            level.data.substr(level.offset + header, static_cast<size_t>(size) - header);
        level.offset += static_cast<size_t>(size);

        auto read_entries = [&](size_t entry_size) {
            size_t count = rd32(content, 4);
            std::vector<Entry2> entries;
            for (size_t i = 0; i < count && 8 + i * entry_size + entry_size <= content.size();
                 ++i) {
                entries.push_back(
                    {rd32(content, 8 + i * entry_size), rd32(content, 8 + i * entry_size + 4)});
            }
            return entries;
        };
        switch (type) {
        case kStsd:
            parse_stsd(track, content);
            break;
        case kStts:
            stts = read_entries(8);
            break;
        case kCtts:
            // Offsets are stored raw; the version-1 signedness is applied
            // when they are consumed.
            ctts = read_entries(8);
            break;
        case kStsc:
            stsc = read_entries(12);
            break;
        case kStco: {
            size_t count = rd32(content, 4);
            for (size_t i = 0; i < count && 8 + i * 4 + 4 <= content.size(); ++i) {
                chunk_offsets.push_back(rd32(content, 8 + i * 4));
            }
            break;
        }
        case kCo64: {
            size_t count = rd32(content, 4);
            for (size_t i = 0; i < count && 8 + i * 8 + 8 <= content.size(); ++i) {
                chunk_offsets.push_back(rd64(content, 8 + i * 8));
            }
            break;
        }
        case kStsz: {
            uniform_size = rd32(content, 4);
            size_t count = rd32(content, 8);
            if (uniform_size != 0) {
                sample_count = count; // Not a table: the media bounds it.
            } else {
                for (size_t i = 0; i < count && 12 + i * 4 + 4 <= content.size(); ++i) {
                    sizes.push_back(rd32(content, 12 + i * 4));
                }
                sample_count = sizes.size();
            }
            break;
        }
        case kStss: {
            size_t count = rd32(content, 4);
            for (size_t i = 0; i < count && 8 + i * 4 + 4 <= content.size(); ++i) {
                sync.push_back(rd32(content, 8 + i * 4));
            }
            break;
        }
        default:
            break;
        }
    }

    if (sample_count == 0 || chunk_offsets.empty())
        return;
    size_t stsc_index = 0;
    int64_t dts = 0;
    size_t sample_index = 0;
    size_t stts_index = 0, stts_left = stts.empty() ? 0 : stts[0].a;
    size_t ctts_index = 0, ctts_left = ctts.empty() ? 0 : ctts[0].a;
    int64_t ctts_value = 0;
    for (size_t chunk = 0; chunk < chunk_offsets.size() && sample_index < sample_count; ++chunk) {
        // The runs of the table are in chunk order.
        while (stsc_index + 1 < stsc.size() && stsc[stsc_index + 1].a <= chunk + 1)
            ++stsc_index;
        uint32_t per_chunk = 0;
        if (stsc_index < stsc.size() && stsc[stsc_index].a <= chunk + 1)
            per_chunk = stsc[stsc_index].b;
        uint64_t offset = chunk_offsets[chunk];
        for (uint32_t s = 0; s < per_chunk && sample_index < sample_count; ++s) {
            const uint32_t sample_size = uniform_size ? uniform_size : sizes[sample_index];
            if (pending_.size() >= MAX_SAMPLES ||
                (uniform_size && sample_index >= MAX_UNIFORM_SAMPLES))
                fail("Corrupt MP4 sample table");
            while (stts_left == 0 && stts_index + 1 < stts.size()) {
                ++stts_index;
                stts_left = stts[stts_index].a;
            }
            uint32_t delta = stts_left ? stts[stts_index].b : 0;
            if (stts_left)
                --stts_left;
            while (ctts_left == 0 && ctts_index + 1 < ctts.size()) {
                ++ctts_index;
                ctts_left = ctts[ctts_index].a;
            }
            if (ctts_left) {
                ctts_value = static_cast<int32_t>(ctts[ctts_index].b);
                --ctts_left;
            }
            bool sync_sample = sync.empty()
                                   ? true
                                   : std::binary_search(sync.begin(), sync.end(), sample_index + 1);
            pending_.push_back(
                SampleOut{offset, sample_size, track_index, sync_sample, dts, dts + ctts_value});
            offset += sample_size;
            dts += delta;
            ++sample_index;
        }
    }
}

void Mp4Demuxer::parse_moof(std::string_view box, uint64_t moof_offset, const DemuxSink &) {
    if (!moov_parsed_)
        fail("The MP4 stream starts with a moof before its moov");
    fragmented_ = true;
    have_base_ = false;
    const size_t waiting = pending_.size();

    // Each traf carries its tfhd (the track and the fragment defaults) and
    // its truns; parse them per traf.
    struct Level {
        std::string_view data;
        size_t offset = 0;
    };

    auto walk_trafs = [&](auto &&handle_traf) {
        std::vector<Level> stack;
        stack.push_back({box, 0});
        while (!stack.empty()) {
            Level &level = stack.back();
            if (level.data.size() - level.offset < 8) {
                stack.pop_back();
                continue;
            }
            uint64_t size = 0;
            uint32_t type = 0;
            size_t header = 0;
            if (!read_box_header(level.data, level.offset, size, type, header) ||
                level.data.size() - level.offset < size) {
                stack.pop_back();
                continue;
            }
            std::string_view content =
                level.data.substr(level.offset + header, static_cast<size_t>(size) - header);
            level.offset += static_cast<size_t>(size);
            if (type == kTraf) {
                handle_traf(content);
            }
        }
    };

    walk_trafs([&](std::string_view traf) {
        Track *track = nullptr;
        uint32_t tfhd_flags = 0;
        // First pass: the tfhd of this traf.
        {
            std::vector<Level> stack;
            stack.push_back({traf, 0});
            while (!stack.empty()) {
                Level &level = stack.back();
                if (level.data.size() - level.offset < 8) {
                    stack.pop_back();
                    continue;
                }
                uint64_t size = 0;
                uint32_t type = 0;
                size_t header = 0;
                if (!read_box_header(level.data, level.offset, size, type, header) ||
                    level.data.size() - level.offset < size) {
                    stack.pop_back();
                    continue;
                }
                std::string_view content =
                    level.data.substr(level.offset + header, static_cast<size_t>(size) - header);
                level.offset += static_cast<size_t>(size);
                if (type == kTfhd) {
                    tfhd_flags = rd32(content, 0) & 0xFFFFFF;
                    int track_id = static_cast<int>(rd32(content, 4));
                    for (Track &t : tracks_) {
                        if (t.id == track_id)
                            track = &t;
                    }
                    if (track == nullptr)
                        return;
                    size_t offset = 8;
                    uint64_t base = 0;
                    bool explicit_base = false;
                    if (tfhd_flags & 0x01) {
                        base = rd64(content, offset);
                        offset += 8;
                        explicit_base = true;
                    }
                    if (tfhd_flags & 0x02)
                        offset += 4; // sample_description_index.
                    if (tfhd_flags & 0x08)
                        track->default_duration = rd32(content, offset), offset += 4;
                    if (tfhd_flags & 0x10)
                        track->default_size = rd32(content, offset), offset += 4;
                    if (tfhd_flags & 0x20)
                        track->default_flags = rd32(content, offset), offset += 4;
                    if (explicit_base) {
                        moof_base_ = base;
                        have_base_ = true;
                    } else if (tfhd_flags & 0x020000) { // default-base-is-moof.
                        moof_base_ = moof_offset;
                        have_base_ = true;
                    } else if (!have_base_) {
                        moof_base_ = prev_fragment_end_ ? prev_fragment_end_ : moof_offset;
                        have_base_ = true;
                    }
                }
            }
        }
        if (track == nullptr)
            return;

        // Second pass: the truns of this traf.
        std::vector<Level> stack;
        stack.push_back({traf, 0});
        while (!stack.empty()) {
            Level &level = stack.back();
            if (level.data.size() - level.offset < 8) {
                stack.pop_back();
                continue;
            }
            uint64_t size = 0;
            uint32_t type = 0;
            size_t header = 0;
            if (!read_box_header(level.data, level.offset, size, type, header) ||
                level.data.size() - level.offset < size) {
                stack.pop_back();
                continue;
            }
            std::string_view content =
                level.data.substr(level.offset + header, static_cast<size_t>(size) - header);
            level.offset += static_cast<size_t>(size);
            if (type != kTrun)
                continue;

            uint32_t flags = rd32(content, 0) & 0xFFFFFF;
            uint32_t version = rd32(content, 0) >> 24;
            size_t count = rd32(content, 4);
            size_t offset = 8;
            int64_t data_offset = 0;
            if (flags & 0x01) {
                data_offset = rds32(content, offset);
                offset += 4;
            }
            uint32_t first_flags = 0;
            if (flags & 0x04) {
                first_flags = rd32(content, offset);
                offset += 4;
            }
            uint64_t position =
                moof_base_ + static_cast<uint64_t>(std::max<int64_t>(0, data_offset));
            int64_t dts = track->dts;
            // Samples without fields of their own take no bytes here, and those
            // no frame can have take none in the mdat either.
            const bool no_frames =
                !(flags & 0x200) && (track->default_size == 0 || track->default_size > MAX_FRAME);
            if (count > (no_frames ? MAX_OVERTAKEN : MAX_FRAGMENT_SAMPLES) ||
                pending_.size() + count > MAX_FRAGMENT_SAMPLES)
                fail("Corrupt MP4 fragment");
            for (size_t i = 0; i < count && offset <= content.size(); ++i) {
                uint32_t duration = track->default_duration;
                uint32_t sample_size = track->default_size;
                uint32_t sample_flags = track->default_flags;
                int64_t cts = 0;
                if (flags & 0x100) {
                    duration = rd32(content, offset);
                    offset += 4;
                }
                if (flags & 0x200) {
                    sample_size = rd32(content, offset);
                    offset += 4;
                }
                if (flags & 0x400) {
                    sample_flags = rd32(content, offset);
                    offset += 4;
                }
                if (flags & 0x800) {
                    cts = version == 1 ? rds32(content, offset)
                                       : static_cast<int64_t>(rd32(content, offset));
                    offset += 4;
                }
                bool first = i == 0;
                uint32_t effective_flags = first && (flags & 0x04) ? first_flags : sample_flags;
                // sample_is_non_sync_sample (bit 16): clear means sync.
                bool sync = (effective_flags & 0x10000) == 0;
                if (track->video || !track->config.empty()) {
                    pending_.push_back(SampleOut{position, sample_size,
                                                 static_cast<uint16_t>(track - tracks_.data()),
                                                 sync, dts, dts + cts});
                }
                position += sample_size;
                dts += duration;
            }
            track->dts = std::min(dts, int64_t(1) << 60);
        }
    });

    // The samples come in the order of the file, unless its tracks interleave.
    const auto by_offset = [](const SampleOut &a, const SampleOut &b) {
        return a.offset < b.offset;
    };
    const auto added = pending_.begin() + static_cast<std::ptrdiff_t>(waiting);
    if (!std::is_sorted(added, pending_.end(), by_offset))
        std::stable_sort(added, pending_.end(), by_offset);
    if (waiting > 0 && added != pending_.end() && by_offset(*added, *(added - 1))) {
        const auto first = std::upper_bound(pending_.begin(), added, *added, by_offset);
        if (added - first > static_cast<std::ptrdiff_t>(MAX_OVERTAKEN))
            fail("Corrupt MP4 fragment");
        std::inplace_merge(first, added, pending_.end(), by_offset);
    }
}

size_t Mp4Demuxer::emit_from_mdat(std::string_view content, uint64_t content_start,
                                  const DemuxSink &sink) {
    // Emits every sample fully contained in [content_start, content_start +
    // content.size()); returns how many bytes of the window it covered, so a
    // sample that straddles the window keeps its bytes for the next feed.
    size_t covered = 0;
    while (!pending_.empty()) {
        const SampleOut &sample = pending_.front();
        if (sample.offset < content_start) {
            fail("The MP4 sample table points before the media of the stream; remux with "
                 "ffmpeg -i input -c copy -movflags +faststart output.mp4");
        }
        if (sample.size > MAX_FRAME) {
            // Not a frame: its bytes are dropped rather than collected.
            last_emitted_end_ = std::max(last_emitted_end_, sample.offset + sample.size);
            pending_.pop_front();
            continue;
        }
        if (sample.size == 0 || sample.offset < last_emitted_end_) {
            // Nothing to send, or bytes that were sent already: a table may
            // point at the same ones any number of times.
            pending_.pop_front();
            continue;
        }
        if (sample.offset + sample.size > content_start + content.size()) {
            covered = static_cast<size_t>(
                std::min<uint64_t>(sample.offset - content_start, content.size()));
            break;
        }
        emit_sample(sample, content.substr(sample.offset - content_start, sample.size), sink);
        covered = static_cast<size_t>(sample.offset - content_start) + sample.size;
        last_emitted_end_ = std::max(last_emitted_end_, sample.offset + sample.size);
        pending_.pop_front();
    }
    // No sample waits for these bytes: other tracks, padding, or the media of
    // a file whose index is at the end, which is replayed once that is known.
    if (pending_.empty())
        covered = content.size();
    return covered;
}

void Mp4Demuxer::emit_sample(const SampleOut &sample, std::string_view bytes,
                             const DemuxSink &sink) {
    const Track &track = tracks_[sample.track];
    if (track.config.empty())
        return; // A codec we do not publish.

    DemuxFrame frame;
    int64_t timescale = track.timescale ? track.timescale : 1000;
    frame.dts_ms = to_ms(sample.dts, timescale);
    frame.pts_ms = to_ms(sample.pts, timescale);
    if (track.video) {
        frame.kind = DemuxFrame::Kind::Video;
        frame.keyframe = sample.sync;
        // Length-prefixed (AVCC) NAL units → Annex-B.
        size_t length_size = track.length_size ? track.length_size : 4;
        std::string &annexb = frame.data;
        size_t offset = 0;
        while (offset + length_size <= bytes.size()) {
            uint64_t length = 0;
            for (size_t i = 0; i < length_size; ++i) {
                length = (length << 8) | static_cast<unsigned char>(bytes[offset + i]);
            }
            offset += length_size;
            if (length == 0 || offset + length > bytes.size())
                break;
            annexb.append("\x00\x00\x00\x01", 4);
            annexb.append(bytes.substr(offset, static_cast<size_t>(length)));
            offset += static_cast<size_t>(length);
        }
        if (frame.keyframe)
            frame.config = track.config;
    } else {
        frame.kind = DemuxFrame::Kind::Audio;
        frame.data = std::string(bytes);
        frame.config = track.config;
    }
    sink(std::move(frame));
}

} // namespace tgrtmp
