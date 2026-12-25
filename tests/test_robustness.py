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
