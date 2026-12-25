"""Damaged input, jumping timelines and lifetimes: nothing a source or a
server sends may crash the process, stall the stream or leak."""

import gc
import io
import os
import socket
import struct
import subprocess
import sys
import threading
import time
import weakref

import pytest

import tgrtmp
import tgrtmp._core as core

from rtmp_test_server import RtmpTestServer
from test_publisher import ASC, interframe, keyframe
from test_recovery import _encode, video, wait_for

URL = "rtmp://127.0.0.1:{}/live"


@pytest.fixture()
def session():
    with RtmpTestServer() as server:
        client = core.connect(URL.format(server.port), "key")
        publisher = core.Publisher()
        publisher.attach(client)
        yield server, publisher
        publisher.stop()
        client.close()


def box(kind, body):
    return struct.pack(">I", 8 + len(body)) + kind + body


def packet(pid, payload):
    """One TS packet that starts a payload unit, stuffed to its size."""
    head = bytes([0x47, 0x40 | (pid >> 8), pid & 0xFF])
    pad = 184 - len(payload)
    field = bytes([pad - 1]) + (b"\0" + b"\xff" * (pad - 2) if pad > 1 else b"")
    return head + b"\x30" + field + payload


PAT = b"\0\0\xb0\x0d\0\1\xc1\0\0\0\1\xf0\0CRC!"
PMT = b"\0\2\xb0\x12\0\1\xc1\0\0\xe1\0\xf0\0\x0f\xe1\1\xf0\0CRC!"


def resident_mb():
    with open("/proc/self/statm") as statm:
        return int(statm.read().split()[1]) * os.sysconf("SC_PAGESIZE") // 2**20


# ---- Timelines


class Bytes:
    """A live source: it can only be read."""

    def __init__(self, data):
        self._data = io.BytesIO(data)

    def read(self, size):
        return self._data.read(size)


@pytest.mark.parametrize(
    "offsets",
    [
        (1000, 0),  # The channel restarts.
        (0, 1000),  # It skips ahead.
        (95443.7 - 1.4 - 3,),  # The 33-bit clock wraps, every 26.5 hours.
    ],
    ids=["back", "ahead", "wrap"],
)
def test_a_new_source_timeline_keeps_the_video_clock(tmp_path, offsets):
    """The stream clock must not notice what the source clock does: video
    with frozen timestamps or huge composition times is dropped by the
    server, which then keeps the audio only."""
    data = b""
    for index, offset in enumerate(offsets):
        path = tmp_path / f"{index}.ts"
        seconds = 4 if len(offsets) > 1 else 8
        _encode(path, seconds, "-output_ts_offset", str(offset))
        data += path.read_bytes()

    with RtmpTestServer() as server:
        player = tgrtmp.publish(Bytes(data), URL.format(server.port), "key")
        try:
            assert wait_for(lambda: len(video(server)) >= 60, 12), player.stats
        finally:
            player.stop()
        frames = video(server)[:60]
        audio = [message[1] for message in server.media if message[0] == 8]

    steps = [b[0] - a[0] for a, b in zip(frames, frames[1:])]
    # 10 fps. Across a jump at most the look-ahead is lost.
    assert min(steps) >= 40, steps
    assert max(steps) <= 1500, steps
    assert max(abs(composition) for _, composition in frames) <= 500
    assert abs(frames[-1][0] - min(audio, key=lambda t: abs(t - frames[-1][0]))) < 200


def test_a_jump_keeps_the_sequence_header(session):
    """The jump drops what is queued. The sequence header among it has to
    come again: without it the server has video it can not decode."""
    server, publisher = session
    publisher.feed_audio(0, ASC, b"a")
    publisher.feed_video(500, 500, keyframe(), True, b"C")
    publisher.on_discontinuity()
    for index in range(8):
        key = index % 4 == 0
        at = 600 + index * 50
        publisher.feed_video(
            at, at, keyframe() if key else interframe(), key, b"C" if key else b""
        )
    assert wait_for(lambda: sum(m[0] == 9 for m in server.media) >= 5)
    kinds = [m[3][:2] for m in server.media if m[0] == 9]
    assert kinds[:2] == [b"\x17\x00", b"\x17\x01"]
    assert kinds.count(b"\x17\x00") == 1
    assert len(server.metadata_all) == 1


def test_a_track_far_ahead_never_blocks_the_feeder(session):
    """Audio of the timeline before the jump arrives after it: waiting until
    it is due would silence the stream for hours."""
    _, publisher = session
    far = 95443000
    publisher.feed_video(far, far, keyframe(), True, b"C")
    publisher.on_discontinuity()
    publisher.feed_video(0, 0, interframe(), False, b"")
    feeder = threading.Thread(
        target=publisher.feed_audio, args=(far, ASC, b"a"), daemon=True
    )
    feeder.start()
    feeder.join(3)
    assert not feeder.is_alive()


def test_a_gap_in_the_source_adds_no_skew(session):
    _, publisher = session
    publisher.feed_video(0, 0, keyframe(), True, b"C")
    publisher.feed_audio(0, ASC, b"a")
    time.sleep(2.5)
    publisher.feed_video(100, 100, interframe(), False, b"")
    time.sleep(0.3)
    publisher.feed_audio(500, ASC, b"a")
    assert publisher.av_skew_ms == 0


def test_the_last_frame_of_a_file_is_published(tmp_path):
    path = _encode(tmp_path / "short.ts", 2)
    with RtmpTestServer() as server:
        player = tgrtmp.publish(
            path, URL.format(server.port), "key", freeze_interval=60
        )
        try:
            assert wait_for(lambda: len(video(server)) >= 20, 6), len(video(server))
        finally:
            player.stop()


# ---- Lifetimes


def test_the_logger_is_released():
    class Logger:
        def __call__(self, message):
            pass

    for cycle in (False, True):
        logger = Logger()
        gone = weakref.ref(logger)
        publisher = core.Publisher()
        if cycle:
            logger.publisher = publisher
        publisher.set_logger(logger)
        del logger, publisher
        gc.collect()
        assert gone() is None


def test_a_stopped_player_is_released(tmp_path):
    path = _encode(tmp_path / "short.ts", 2)
    with RtmpTestServer() as server:
        player = tgrtmp.publish(path, URL.format(server.port), "key")
        assert wait_for(lambda p=player: p.position > 0.3)
        player.stop()
        gone = weakref.ref(player)
        del player
        gc.collect()
        assert gone() is None


def test_a_source_keeps_its_sink():
    class Sink(core.CollectorSink):
        pass

    sink = Sink()
    held = weakref.ref(sink)
    source = core.Source(sink)
    del sink
    gc.collect()
    assert held() is not None, "the source writes to freed memory"
    source.feed(packet(0, PAT) * 20)
    del source
    gc.collect()
    assert held() is None


def test_a_connection_dropped_mid_send_is_safe():
    big = keyframe() + b"\x55" * 3000000
    for _ in range(10):
        with RtmpTestServer() as server:
            client = core.connect(URL.format(server.port), "key")
            publisher = core.Publisher()
            publisher.attach(client)
            publisher.feed_video(0, 0, big, True, b"C")
            publisher.detach()
            del client
            publisher.stop()


def test_a_silent_server_times_out():
    with socket.create_server(("127.0.0.1", 0)) as listener:
        started = time.monotonic()
        with pytest.raises(RuntimeError, match="[Tt]imed out"):
            core.connect(
                URL.format(listener.getsockname()[1]),
                "key",
                connect_timeout=1.0,
                command_timeout=1.0,
            )
        assert time.monotonic() - started < 5


# ---- Damaged input


@pytest.mark.parametrize(
    "section", [b"\0\0\xb0\0", b"\0\0\xb0\4aaaa"], ids=["empty", "short"]
)
def test_short_ts_tables_are_ignored(section):
    source = core.Source(core.CollectorSink())
    source.feed(packet(0, section) * 20)
    source.feed((packet(0, PAT) + packet(0x1000, b"\0\2" + section[2:])) * 20)


@pytest.mark.parametrize("index", [13, 14, 15])
def test_reserved_aac_rates_are_refused(index):
    with pytest.raises(RuntimeError):
        core.aac_sample_rate(((2 << 11) | (index << 7) | (2 << 3)).to_bytes(2, "big"))

    adts = bytes([0xFF, 0xF1, (1 << 6) | (index << 2), 0x80, 1, 0x7F, 0xFC]) + b"abcd"
    pes = b"\0\0\1\xc0\0\0\x80\x80\5\x21\0\1\0\1" + adts
    collector = core.CollectorSink()
    source = core.Source(collector)
    source.feed(packet(0, PAT) + packet(0x1000, PMT) + packet(0x101, pes) * 4)


def test_damaged_mp4_tables_fail_cleanly():
    head = box(b"ftyp", b"isom")
    tables = [
        box(b"stsz", struct.pack(">III", 0, 1, 0xFFFFFFF0)),
        box(b"stsz", b""),
        box(b"stco", struct.pack(">II", 0, 0xFFFFFFF0)),
    ]
    traks = [box(b"mdia", box(b"minf", box(b"stbl", table))) for table in tables] + [
        box(b"tkhd", b"") + box(b"mdia", box(b"mdhd", b"") + box(b"hdlr", b""))
    ]
    for trak in traks:
        with pytest.raises(RuntimeError):
            core.Source(core.CollectorSink()).feed(
                head + box(b"moov", box(b"trak", trak))
            )


def test_an_mp4_without_media_ends_with_an_error(tmp_path):
    """The index is there, the media is not: this must not play forever."""
    path = _encode(tmp_path / "a.mp4", 2, "-movflags", "+faststart")
    data = open(path, "rb").read()
    at = data.index(b"mdat") - 4
    with open(path, "wb") as out:
        out.write(data[:at])
    with RtmpTestServer() as server:
        player = tgrtmp.publish(path, URL.format(server.port), "key")
        try:
            assert wait_for(lambda: player.stopped, 5), "it plays nothing, forever"
            assert "no media" in player.error
        finally:
            threading.Thread(target=player.stop, daemon=True).start()


@pytest.mark.skipif(not os.path.exists("/proc/self/statm"), reason="needs /proc")
def test_the_media_before_an_mp4_index_is_not_buffered():
    source = core.Source(core.CollectorSink())
    source.feed(box(b"ftyp", b"isom") + struct.pack(">I", 8 + 200_000_000) + b"mdat")
    before = resident_mb()
    for _ in range(199):
        source.feed(b"\1" * 1_000_000)
    assert resident_mb() - before < 30


@pytest.mark.skipif(not os.path.exists("/proc/self/statm"), reason="needs /proc")
def test_a_damaged_mkv_resumes_at_the_next_cluster(tmp_path):
    path = _encode(tmp_path / "a.mkv", 20, "-cluster_time_limit", "1000")
    data = open(path, "rb").read()
    collector = core.CollectorSink()
    whole = core.Source(collector)
    whole.feed(data)
    expected = len(collector.frames)

    collector.clear()
    source = core.Source(collector)
    half = len(data) // 2
    source.feed(data[:half])
    before = resident_mb()
    for _ in range(60):
        source.feed(b"\0" * 1_000_000)
    assert resident_mb() - before < 30
    source.feed(data[half:])
    assert len(collector.frames) >= expected * 0.85


def test_deeply_nested_amf0_is_refused():
    with pytest.raises(RuntimeError):
        core.amf0_decode(b"\x0a\0\0\0\1" * 200_000)


def test_a_chunk_in_pieces_applies_its_delta_once():
    first = core.chunk_write(3, 20, 0, 1000, b"x" * 10)
    second = bytes([0x43]) + b"\0\0\x28" + b"\0\0\x0a" + bytes([20]) + b"y" * 10
    parser = core.ChunkParser()
    messages = parser.feed(first)
    for byte in second:
        messages += parser.feed(bytes([byte]))
    assert [message[1] for message in messages] == [1000, 1040]


def test_a_422_picture_keeps_its_height(tmp_path):
    """4:2:2 halves the columns only: 1080 lines crop from 1088, not 1072."""
    path = tmp_path / "a.h264"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=1920x1080:rate=1:duration=1",
        ]
        + ["-c:v", "libx264", "-pix_fmt", "yuv422p", str(path)],
        check=True,
        capture_output=True,
    )
    assert core.avcc_describe(path.read_bytes())["height"] == 1080


def test_players_can_share_their_input():
    """The core counted references to its input without holding the GIL: two
    threads feeding the same bytes lost count, freeing them early or never."""
    data = bytes(range(100))
    before = sys.getrefcount(data)

    def feed():
        publisher = core.Publisher()
        for _ in range(100_000):
            publisher.feed_audio(0, data, data)
        publisher.stop()

    threads = [threading.Thread(target=feed) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sys.getrefcount(data) == before


# ---- Hostile input: a few bytes must not cost gigabytes


def full(kind, body):
    return box(kind, b"\0\0\0\0" + body)


def aac_moov(table=b"", extra=b""):
    esds = (
        b"\x03\x19\0\0\0\x04\x11\x40\x15" + b"\0" * 11 + b"\x05\x02\x11\x90\x06\x01\x02"
    )
    entry = (
        b"\0" * 7 + b"\1" + b"\0" * 8 + struct.pack(">HHHHI", 2, 16, 0, 0, 48000 << 16)
    )
    stsd = full(
        b"stsd", struct.pack(">I", 1) + box(b"mp4a", entry + full(b"esds", esds))
    )
    media = (
        full(b"mdhd", b"\0" * 8 + struct.pack(">II", 48000, 0) + b"\0" * 4)
        + full(b"hdlr", b"\0" * 4 + b"soun" + b"\0" * 13)
        + box(b"minf", box(b"stbl", stsd + table))
    )
    head = full(b"tkhd", b"\0" * 8 + struct.pack(">I", 1) + b"\0" * 68)
    trak = box(b"trak", head + box(b"mdia", media))
    return box(b"ftyp", b"isom\0\0\0\0") + box(b"moov", trak + extra)


FRAGMENTED = aac_moov(
    extra=box(b"mvex", full(b"trex", struct.pack(">IIIII", 1, 1, 1024, 4, 0)))
)


def moof(count, size):
    """A fragment of `count` samples that take no bytes of their own in it."""
    tfhd = box(b"tfhd", struct.pack(">IIII", 0x020018, 1, 1024, size))
    # tfhd 24, trun 20, traf 8 and moof 8 bytes, then the header of the mdat.
    trun = box(b"trun", struct.pack(">III", 1, count, 24 + 20 + 16 + 8))
    return box(b"moof", box(b"traf", tfhd + trun))


def growth_of(feed):
    gc.collect()
    before = resident_mb()
    feed()
    return resident_mb() - before


def test_an_mp4_box_nothing_needs_is_not_buffered():
    sink = core.CollectorSink()
    source = core.Source(sink)
    source.feed(FRAGMENTED + moof(1, 4) + box(b"mdat", b"AAAA"))
    length = 200 * 2**20

    def feed():
        source.feed(struct.pack(">I", length + 8) + b"free")
        for _ in range(200):
            source.feed(bytes(2**20))

    assert growth_of(feed) < 30
    source.feed(moof(2, 4) + box(b"mdat", b"BBBBCCCC"))
    assert [frame["data"] for frame in sink.frames] == [b"AAAA", b"BBBB", b"CCCC"]


def test_an_endless_mp4_index_is_refused():
    source = core.Source(core.CollectorSink())
    with pytest.raises(RuntimeError, match="Corrupt MP4 index"):
        source.feed(box(b"ftyp", b"isom") + struct.pack(">I", 0xFFFFFFF0) + b"moov")


@pytest.mark.parametrize("count", [2**22 + 1, 2**24 - 1, 2**32 - 1])
def test_a_tiny_mp4_index_can_not_declare_endless_samples(count):
    table = (
        full(b"stts", struct.pack(">III", 1, 0xFFFFFFFF, 1024))
        + full(b"stsc", struct.pack(">IIII", 1, 1, 0xFFFFFFFF, 1))
        + full(b"stsz", struct.pack(">II", 4, count))
        + full(b"stco", struct.pack(">II", 1, 5000))
    )
    source = core.Source(core.CollectorSink())

    def feed():
        with pytest.raises(RuntimeError, match="Corrupt MP4 sample table"):
            source.feed(aac_moov(table))

    assert growth_of(feed) < 250


def test_tiny_mp4_fragments_can_not_declare_endless_samples():
    source = core.Source(core.CollectorSink())

    def feed():
        source.feed(FRAGMENTED)
        with pytest.raises(RuntimeError, match="Corrupt MP4 fragment"):
            for _ in range(20):
                source.feed(moof(2**18, 4))

    assert growth_of(feed) < 100


def test_tiny_mp4_fragments_can_not_keep_the_cpu_busy():
    """Each fragment of a few bytes had every waiting sample sorted again."""

    def fragment(count, at):
        tfhd = box(b"tfhd", struct.pack(">IIII", 0x020018, 1, 1024, 4))
        trun = box(b"trun", struct.pack(">III", 1, count, at))
        return box(b"moof", box(b"traf", tfhd + trun))

    source = core.Source(core.CollectorSink())
    source.feed(FRAGMENTED + fragment(2**19, 2**30))
    began = time.monotonic()
    with pytest.raises(RuntimeError, match="Corrupt MP4 fragment"):
        for index in range(200):
            source.feed(fragment(1, 2**29 - index * 200))
    assert time.monotonic() - began < 1


def test_mp4_samples_that_share_their_bytes_are_sent_once():
    count = 2**16
    head = aac_moov()
    table = (
        full(b"stts", struct.pack(">III", 1, count, 1024))
        + full(b"stsc", struct.pack(">IIII", 1, 1, 1, 1))
        + full(b"stsz", struct.pack(">II", 2**16, count))
    )
    offset = len(head) + len(table) + 12 + 4 + 4 * count + 8
    head = aac_moov(
        table
        + full(b"stco", struct.pack(">I", count) + struct.pack(">I", offset) * count)
    )
    sink = core.CollectorSink()
    source = core.Source(sink)

    def feed():
        source.feed(head)
        source.feed(struct.pack(">I", 2**20) + b"mdat" + bytes(2**20 - 8))

    assert growth_of(feed) < 100
    assert len(sink.frames) == 1


def test_an_mp4_sample_no_message_can_carry_is_not_buffered():
    sink = core.CollectorSink()
    source = core.Source(sink)
    source.feed(FRAGMENTED + moof(1, 200 * 2**20))

    def feed():
        source.feed(struct.pack(">I", 200 * 2**20 + 8) + b"mdat")
        for _ in range(200):
            source.feed(bytes(2**20))

    assert growth_of(feed) < 30
    source.feed(moof(1, 4) + box(b"mdat", b"AAAA"))
    assert [frame["data"] for frame in sink.frames] == [b"AAAA"]


def test_an_endless_ts_unit_is_given_up():
    sink = core.CollectorSink()
    source = core.Source(sink)
    pmt = PMT.replace(b"\x0f\xe1\1", b"\x1b\xe1\1")
    unit = b"\0\0\1\xe0\0\0\x80\x80\5\x21\0\1\0\1" + interframe()
    source.feed(packet(0, PAT) + packet(0x1000, pmt) + packet(0x101, unit))

    def feed():
        rest = (b"\x47\x01\x01\x10" + b"\x11" * 184) * 5000
        for _ in range(200):
            source.feed(rest)

    assert growth_of(feed) < 30
    source.feed(packet(0x101, unit) * 2)
    assert [frame["data"] for frame in sink.frames] == [interframe()]


def test_a_source_whose_clock_stands_still_does_not_fill_the_memory():
    with RtmpTestServer(stall_after_media=1) as server:
        client = core.connect(URL.format(server.port), "key")
        publisher = core.Publisher()
        publisher.attach(client)
        config = core.avcc_describe(keyframe())["record"]
        frame = keyframe() + bytes([1]) * 2**20
        stop = threading.Event()

        def feed():
            for _ in range(300):
                if stop.is_set():
                    return
                publisher.feed_video(0, 0, frame, True, config)

        before = resident_mb()
        feeder = threading.Thread(target=feed)
        feeder.start()
        try:
            feeder.join(2)
            assert feeder.is_alive()  # Held back.
            assert resident_mb() - before < 120
        finally:
            stop.set()
            client.close()
            publisher.stop()
            feeder.join(5)
            server.release.set()


def test_a_frame_no_message_can_carry_does_not_break_the_stream(session):
    server, publisher = session
    config = core.avcc_describe(keyframe())["record"]
    publisher.feed_video(0, 0, keyframe(), True, config)
    publisher.feed_video(40, 40, interframe() + bytes([1]) * 17 * 2**20, False, b"")
    publisher.feed_video(80, 80, interframe(), False, b"")  # Refers to it.
    publisher.feed_video(120, 120, keyframe(), True, config)
    assert publisher.drain(3)
    assert publisher.connected
    assert wait_for(lambda: len([m for m in server.media if m[0] == 9]) == 3)
    assert publisher.frames_dropped == 2
