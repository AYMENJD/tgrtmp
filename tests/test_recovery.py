"""Failures a stream must outlive: dropped and stalled connections, pauses,
restarting timelines and broken queue items; exercised over the loopback
server with real media."""

import os
import subprocess
import sys
import textwrap
import threading
import time

import pytest

import tgrtmp

from rtmp_test_server import RtmpTestServer

URL = "rtmp://127.0.0.1:{}/live"
TESTS = os.path.dirname(os.path.abspath(__file__))


def wait_for(predicate, timeout=15.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def _encode(path, seconds, *args, size="160x120"):
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=size={size}:rate=10:duration={seconds}",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={seconds}",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-g",
            "10",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "48k",
            *args,
            str(path),
        ],
        check=True,
        capture_output=True,
    )
    return str(path)


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    directory = tmp_path_factory.mktemp("recovery")
    return {
        "ts": _encode(directory / "a.ts", 20),
        "mkv": _encode(directory / "a.mkv", 20),
        "mp4": _encode(directory / "a.mp4", 20, "-movflags", "+faststart"),
        "tail": _encode(directory / "tail.mp4", 20),
        "short": _encode(directory / "short.ts", 2),
        # A recording of a live timeline: its clock starts at 1 hour.
        "late": _encode(directory / "late.ts", 2, "-output_ts_offset", "3600"),
    }


@pytest.fixture()
def server():
    with RtmpTestServer() as instance:
        yield instance


@pytest.fixture()
def play(server):
    players = []

    def make(source, **options):
        options.setdefault("freeze_interval", 0.1)
        options.setdefault("reconnect_delay", 0.2)
        options.setdefault("wait_video_ms", 500)
        lines = []
        player = tgrtmp.publish(
            source, URL.format(server.port), "key", log=lines.append, **options
        )
        player.lines = lines
        players.append(player)
        return player

    yield make

    for player in players:
        player.stop()


def video(server, start=0):
    """(timestamp, signed composition time) of every video frame."""
    out = []
    for type_id, timestamp, _, payload in server.media[start:]:
        if type_id == 9 and payload[1] == 1:
            composition = int.from_bytes(payload[2:5], "big")
            if composition & 0x800000:
                composition -= 1 << 24
            out.append((timestamp, composition))
    return out


@pytest.mark.parametrize("kind", ["ts", "mkv", "mp4", "tail"])
def test_a_drop_resumes_the_file(server, play, clips, kind):
    """The connection dies mid-file: the player notices at once, reconnects
    and carries on from where it was, whatever the container."""
    player = play(clips[kind])
    assert wait_for(lambda: player.position >= 3.0), player.lines
    server.drop()
    started = time.monotonic()
    assert wait_for(lambda: len(server.sessions) >= 2, 8), player.lines
    assert time.monotonic() - started < 5

    mark = server.sessions[1]
    assert wait_for(lambda: len(video(server, mark)) >= 10, 8), player.lines
    assert player.error is None
    # The file was not raced through while nobody was listening: only the
    # look-ahead, one chunk and the wait for a keyframe are lost.
    assert wait_for(lambda: player.position >= 3.0, 5)
    assert player.position < 12.0
    assert player.stats["frames_dropped"] < 200


@pytest.mark.parametrize("kind", ["ts", "mkv", "mp4", "tail"])
def test_the_stream_helper_resumes_after_a_drop(server, clips, kind):
    done = threading.Event()
    lines, errors = [], []

    def run():
        try:
            tgrtmp.stream(
                clips[kind],
                URL.format(server.port),
                "key",
                reconnect_delay=0.2,
                stop=done.is_set,
                log=lines.append,
            )
        except Exception as error:
            errors.append(error)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    try:
        assert wait_for(lambda: len(video(server)) >= 20), lines
        server.drop()
        assert wait_for(lambda: len(server.sessions) >= 2, 8), (lines, errors)
        mark = server.sessions[1]
        assert wait_for(lambda: len(video(server, mark)) >= 10, 8), (lines, errors)
        assert errors == []
    finally:
        done.set()
        thread.join(timeout=15)


def test_a_drop_while_paused_reconnects(server, play, clips):
    """A paused player still owns a connection: losing it must be noticed
    without waiting for play()."""
    player = play(clips["ts"])
    assert wait_for(lambda: player.position >= 1.5)
    player.pause()
    time.sleep(0.5)
    server.drop()
    assert wait_for(lambda: len(server.sessions) >= 2, 5), player.lines


def test_the_retry_delay_resets_after_a_healthy_session(server, play, clips):
    """Drops hours apart are unrelated: each one starts from the short
    delay instead of inheriting the patience of all the earlier ones."""
    player = play(clips["ts"], reconnect_delay=0.4, max_reconnect_delay=1.0, loop=True)
    for count in range(1, 4):
        assert wait_for(lambda: len(server.sessions) >= count, 8), player.lines
        time.sleep(1.3)
        server.drop()
    assert wait_for(lambda: len(server.sessions) >= 4, 8), player.lines
    waits = [line for line in player.lines if "retrying in" in line]
    assert len(waits) >= 3
    # 0.4s formats as "0 seconds", the 1.0s cap as "1 seconds".
    assert all("retrying in 0 seconds" in line for line in waits), waits


def test_resuming_a_pause_keeps_the_timeline_sane(server, play, clips):
    """The still frames of a pause run ahead of the source: resuming must not
    pin the video clock to them until the source catches up."""
    player = play(clips["ts"])
    assert wait_for(lambda: player.position >= 2.0)
    player.pause()
    time.sleep(5.0)
    player.play()
    time.sleep(0.5)
    mark = len(server.media)
    time.sleep(3.0)

    frames = video(server, mark)
    assert len(frames) >= 20
    # 10 fps with no B-frames: 100ms steps, presented when decoded.
    steps = [b[0] - a[0] for a, b in zip(frames, frames[1:])]
    assert max(steps) <= 250, steps
    assert min(steps) >= 40, steps
    assert max(abs(composition) for _, composition in frames) <= 200, frames
    assert abs(player.av_skew_ms) <= 50


def test_looping_a_late_timeline_leaves_no_gap(server, play, clips):
    """A recording whose clock starts at an hour must loop as one that
    starts at zero: the next pass follows the last one."""
    player = play(clips["late"], loop=True)
    assert wait_for(lambda: player.stats["loops"] >= 2, 12), (
        player.stats,
        player.lines,
    )
    frames = video(server)
    assert max(b[0] - a[0] for a, b in zip(frames, frames[1:])) <= 400


def test_skipping_twice_leaves_no_gap(server, play, clips):
    """A second next() before the first one's media produced a frame must
    not add the length of the previous media to the timeline again."""
    player = play(clips["ts"], playlist=[clips["short"], clips["mkv"]])
    assert wait_for(lambda: player.position >= 4.0)

    installs = []
    install = player._install

    def install_and_skip(source):
        install(source)
        installs.append(source)
        if len(installs) == 1:
            player.next()

    player._install = install_and_skip
    player.next()
    assert wait_for(lambda: len(installs) == 2, 5)
    mark = len(server.media)
    assert wait_for(lambda: len(video(server, mark)) >= 20, 4), player.stats


def test_a_missing_queue_item_is_skipped(server, play, clips, tmp_path):
    """A queued file that is gone costs a log line, not the connection."""
    player = play(clips["short"], playlist=[str(tmp_path / "gone.ts"), clips["mkv"]])
    assert wait_for(
        lambda: player.playlist.index == 1 and player.position >= 1.0, 10
    ), (player.stats, player.lines)
    assert len(server.sessions) == 1, player.lines
    assert any("gone.ts" in line for line in player.lines)


def test_stopping_at_media_end_opens_nothing_more(server, play, clips):
    opened = []

    def on_media_end(player):
        player.stop()

    player = play(clips["short"], playlist=[clips["ts"]], on_media_end=on_media_end)
    install = player._install
    player._install = lambda source: (opened.append(source), install(source))
    assert wait_for(lambda: player.stopped and not player._thread.is_alive(), 10)
    assert opened == []


def test_a_short_sleep_never_goes_negative(monkeypatch):
    """The clock may pass the deadline between the check and the sleep."""
    import tgrtmp.player as module

    ticks = iter([0.0, 0.05, 0.2, 0.3, 0.4])
    player = module.Player.__new__(module.Player)
    player._stopped = False
    monkeypatch.setattr(module.time, "monotonic", lambda: next(ticks))
    real = time.sleep

    def sleep(seconds):
        if seconds < 0:
            raise ValueError("sleep length must be non-negative")
        real(0)

    monkeypatch.setattr(module.time, "sleep", sleep)
    assert player._sleep(0.1) is True


# ---- Stalls: these used to hang the whole interpreter, so each one runs in
# its own process under a timeout.


def isolated(body, timeout):
    code = (
        "import sys, threading, time\n"
        f"sys.path.insert(0, {TESTS!r})\n"
        "import tgrtmp, tgrtmp._core as core\n"
        "from rtmp_test_server import RtmpTestServer\n"
        "KEY = (b'\\0\\0\\0\\1\\x67\\x42\\0\\x1e\\0\\0\\0\\1\\x68\\xcb'\n"
        "       b'\\0\\0\\0\\1\\x65' + b'\\x55' * 400000)\n"
        "URL = 'rtmp://127.0.0.1:{}/live'\n" + textwrap.dedent(body)
    )
    try:
        run = subprocess.run(
            [sys.executable, "-P", "-c", code],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as expired:
        pytest.fail(f"hung: {(expired.stdout or b'').decode()}")
    assert run.returncode == 0, run.stdout + run.stderr
    return run.stdout


STALLED = """
    # The ticker stands for every other channel in the process.
    gaps = [0.0]
    def tick():
        last = time.monotonic()
        while True:
            time.sleep(0.01)
            now = time.monotonic()
            gaps[0] = max(gaps[0], now - last)
            last = now
    server = RtmpTestServer(stall_after_media=2)
    server.__enter__()
    client = core.connect(URL.format(server.port), 'key')
    publisher = tgrtmp.Publisher()
    publisher.attach(client)
    for index in range(30):
        publisher.feed_video(index * 5, index * 5, KEY, True, b'C')
    assert server.stalled.wait(5)
    time.sleep(0.5)
    threading.Thread(target=tick, daemon=True).start()
    time.sleep(0.1)
    started = time.monotonic()
"""


@pytest.mark.parametrize(
    "action",
    [
        "publisher.detach(); client.close()",
        "client.close(); publisher.stop()",
        "publisher.detach(); client.close(); del client; publisher.stop()",
    ],
)
def test_a_stalled_peer_cannot_block_the_teardown(action):
    """The peer stops reading but keeps the connection open: closing must
    return promptly, and must not freeze the other threads meanwhile."""
    isolated(
        STALLED
        + f"""
    {action}
    elapsed = time.monotonic() - started
    assert elapsed < 5, elapsed
    assert gaps[0] < 1.0, gaps
    server.release.set()
    """,
        timeout=25,
    )


def test_a_stalled_player_reconnects(tmp_path):
    """A connection that accepts no data is closed after send_timeout, and
    the next one carries the stream."""
    # The bitrate fills the socket buffers within a second or two.
    media = _encode(
        tmp_path / "noise.ts",
        20,
        "-qp",
        "0",
        "-vf",
        "noise=alls=60:allf=t",
        size="640x360",
    )
    isolated(
        f"""
    server = RtmpTestServer(stall_after_media=2)
    server.__enter__()
    lines = []
    player = tgrtmp.publish({media!r}, URL.format(server.port), 'key',
                            reconnect_delay=0.1, send_timeout=1.0, log=lines.append)
    assert server.stalled.wait(10), lines
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and not any('dropped' in line for line in lines):
        time.sleep(0.05)
    # The server handles one connection at a time: let the next one in.
    server.stall_after_media = None
    server.release.set()
    while time.monotonic() < deadline and len(server.sessions) < 2:
        time.sleep(0.05)
    assert len(server.sessions) >= 2, lines
    started = time.monotonic()
    player.stop()
    assert time.monotonic() - started < 5
    """,
        timeout=40,
    )
