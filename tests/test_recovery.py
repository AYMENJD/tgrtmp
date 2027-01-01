"""Failures a stream must outlive: dropped and stalled connections, pauses,
restarting timelines and broken queue items; exercised over the loopback
server with real media."""

import os
import socket
import subprocess
import sys
import textwrap
import threading
import time
from http.client import IncompleteRead
from pathlib import Path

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
            [sys.executable, "-c", code],
            cwd=Path(__file__).parent,  # Away from the sources, which have no _core.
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


class Live:
    """A live source over a file: it reads on, and can not go back."""

    def __init__(self, path, end=True):
        self._file = open(path, "rb")
        self._end = end
        self.closed = False

    def read(self, size):
        data = self._file.read(min(size, 4096))
        if not data and not self._end:
            time.sleep(0.05)
            self._file.seek(0)
            return self.read(size)
        return data

    def close(self):
        self.closed = True
        self._file.close()


@pytest.mark.parametrize("kind", ["ts", "mp4", "tail", "mkv"])
def test_a_file_plays_after_a_live_source_with_a_window(server, play, clips, kind):
    player = play(Live(clips["short"]), buffer_size=1_000_000, playlist=[clips[kind]])
    assert player.window_bytes is not None
    assert wait_for(lambda: player.playlist.index == 0 and player.position > 1)
    assert player.error is None
    assert player.window_bytes is None  # A file needs none.
    assert len(server.sessions) == 1
    times = [at for at, _ in video(server)]
    assert all(0 < b - a < 500 for a, b in zip(times, times[1:])), times


def test_every_live_source_gets_a_window_of_its_own(server, play, clips):
    first, second = Live(clips["ts"], end=False), Live(clips["ts"], end=False)
    player = play(first, buffer_size=200_000)
    assert wait_for(lambda: player.position > 0.5)
    reader = player._window._thread

    player.play_next(second)
    assert player.next()
    assert wait_for(lambda: player.playlist.index == 0 and player.position > 0.5)
    assert player.window_bytes is not None
    assert wait_for(lambda: not reader.is_alive()), "the old window still reads"
    assert not first.closed, "the source belongs to the user"

    last = player._window._thread
    player.stop()
    assert wait_for(lambda: not last.is_alive()), "the window outlived its player"
    assert len(server.sessions) == 1


# A download that breaks off does not raise an OSError.
@pytest.mark.parametrize("error", [OSError("hung up"), IncompleteRead(b"")])
@pytest.mark.parametrize("window", [0, 10_000_000])
def test_a_source_that_fails_once_goes_on(server, play, clips, error, window):
    class Flaky(Live):
        failed = False

        def read(self, size):
            if not self.failed and self._file.tell() > 40_000:
                self.failed = True
                raise error
            return super().read(size)

    player = play(Flaky(clips["ts"]), buffer_size=window)
    assert wait_for(lambda: len(server.sessions) == 2)
    before = player.video_frames_sent
    assert wait_for(lambda: player.video_frames_sent > before + 10), "never went on"
    assert player.error is None


@pytest.mark.parametrize("window", [0, 10_000_000])
def test_a_source_with_a_mistake_ends_the_player(server, play, window):
    class Wrong:
        def read(self, size):
            return self.nothing

    player = play(Wrong(), buffer_size=window)
    assert wait_for(lambda: player.stopped)
    assert "nothing" in player.error


@pytest.fixture(scope="module")
def broken(tmp_path_factory, clips):
    """Files that open and can not be published."""
    directory = tmp_path_factory.mktemp("broken")
    (directory / "text.mp4").write_bytes(b"this is not a video at all" * 1000)
    (directory / "empty.mp4").write_bytes(b"")
    subprocess.run(
        ["ffmpeg", "-y", "-i", clips["short"], "-c:v", "libx265", "-c:a", "copy"]
        + ["-preset", "ultrafast", str(directory / "hevc.mp4")],
        check=True,
        capture_output=True,
    )
    kinds = ("text", "empty", "hevc", "missing")
    return {kind: str(directory / f"{kind}.mp4") for kind in kinds}


@pytest.mark.parametrize("kind", ["text", "empty", "hevc", "missing"])
def test_a_bad_queue_item_is_skipped(server, play, clips, broken, kind):
    ends = []
    player = play(
        clips["short"],
        playlist=[broken[kind], clips["ts"]],
        on_media_end=lambda player: ends.append(player.playlist.index),
    )
    assert wait_for(lambda: player.playlist.index == 1 and player.position > 0.5)
    assert player.error is None
    assert ends == [None, 0]  # A bot that counts on it hears of the skip.
    assert len([line for line in player.lines if "skipping" in line]) == 1
    assert len(server.sessions) == 1
    times = [at for at, _ in video(server)]
    assert times == sorted(times)


def test_a_bad_first_source_gives_way_to_the_queue(server, play, clips, broken):
    player = play(broken["text"], playlist=[clips["ts"]])
    assert wait_for(lambda: player.position > 0.5)
    assert player.error is None
    assert len(server.sessions) == 1


def test_a_closed_file_in_the_queue_is_skipped(server, play, clips):
    handle = open(clips["ts"], "rb")
    handle.close()
    player = play(clips["short"], playlist=[handle, clips["ts"]])
    assert wait_for(lambda: player.playlist.index == 1 and player.position > 0.5)
    assert player.error is None


@pytest.mark.parametrize("missing", [False, True])
def test_a_bad_last_item_keeps_the_picture(server, play, clips, broken, missing):
    ends = []
    player = play(
        clips["short"],
        playlist=["/no/such/file.mp4" if missing else broken["text"]],
        on_media_end=lambda player: ends.append(1),
    )
    assert wait_for(lambda: len(ends) == 2)
    sent = player.video_frames_sent
    assert wait_for(lambda: player.video_frames_sent > sent + 3), "the stream is silent"

    # And what comes later plays, on the same connection.
    player.add(clips["ts"])
    assert wait_for(lambda: player.playlist.index == 1 and player.position > 0.5)
    assert player.error is None
    assert len(server.sessions) == 1


def test_a_cycle_of_bad_items_does_not_spin(server, play, clips, broken):
    player = play(clips["short"], playlist=[broken["text"]], loop="all")
    assert wait_for(lambda: any("skipping" in line for line in player.lines))
    lines, sent = len(player.lines), player.video_frames_sent
    time.sleep(1)
    assert player.error is None
    assert player.video_frames_sent > sent, "the stream is silent"
    assert len(player.lines) - lines < 40


@pytest.mark.parametrize("loop", [False, "all"])
@pytest.mark.parametrize("missing", [False, True])
def test_nothing_but_bad_media_ends_the_player(server, play, broken, loop, missing):
    queue = ["/no/such/file.mp4"] * 2 if missing else [broken["text"], broken["empty"]]
    player = play(broken["text"], playlist=queue, loop=loop)
    assert wait_for(lambda: player.stopped)
    assert player.error


def test_a_pause_right_after_a_switch_keeps_sending(server, play, clips):
    """The next media has no picture yet: the last one is held."""

    class Slow(Live):
        def read(self, size):
            time.sleep(0.5)
            return super().read(64)

    player = play(clips["ts"])
    assert wait_for(lambda: player.position > 0.5)
    player.play_next(Slow(clips["ts"]))
    player.next()
    assert wait_for(lambda: player.playlist.index == 0)
    player.pause()
    time.sleep(0.7)
    sent = player.video_frames_sent
    assert wait_for(lambda: player.video_frames_sent > sent + 3, timeout=3)


@pytest.mark.parametrize(
    "answer",
    [{"refuse_publish": True}, {"refuse_connect": True}, {"hang_up_on": "publish"}],
)
def test_a_refused_key_is_reported_and_retried(clips, answer):
    lines = []
    with RtmpTestServer(**answer) as server:
        player = tgrtmp.publish(
            clips["ts"],
            URL.format(server.port),
            "key",
            log=lines.append,
            reconnect_delay=0.1,
        )
        try:
            assert wait_for(lambda: player.refused is not None)
            assert player.stats["refused"] == player.refused
            assert player.error is None and not player.stopped
            assert any("Is the stream key right" in line for line in lines)

            for name in answer:  # The server comes round.
                setattr(server, name, None)
            assert wait_for(lambda: player.connected)
            assert player.refused is None
        finally:
            player.stop()


def test_a_lost_server_is_not_a_refusal(clips):
    lines = []
    with RtmpTestServer() as server:
        port = server.port
    player = tgrtmp.publish(clips["ts"], URL.format(port), "key", log=lines.append)
    try:
        assert wait_for(lambda: any("retrying" in line for line in lines))
        assert player.refused is None
    finally:
        player.stop()


@pytest.mark.parametrize("scheme", ["rtmp", "rtmps"])
def test_stop_does_not_wait_for_a_silent_server(clips, scheme):
    """It accepts the connection and never says a word."""
    with socket.create_server(("127.0.0.1", 0)) as listener:
        player = tgrtmp.publish(
            clips["ts"], f"{scheme}://127.0.0.1:{listener.getsockname()[1]}/live", "key"
        )
        peer, _ = listener.accept()
        with peer:
            time.sleep(0.3)
            started = time.monotonic()
            player.stop()
            assert time.monotonic() - started < 2
            assert player.stopped


@pytest.mark.parametrize("command", ["connect", "createStream", "publish"])
def test_stop_does_not_wait_for_an_answer(clips, command):
    with RtmpTestServer(ignore=command) as server:
        player = tgrtmp.publish(clips["ts"], URL.format(server.port), "key")
        assert wait_for(lambda: any(name == command for name, _ in server.commands))
        started = time.monotonic()
        player.stop()
        assert time.monotonic() - started < 2
        assert player.stopped
