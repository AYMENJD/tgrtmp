"""Record what the home page plays: python docs/snippets/record.py

Every program in the demo folder runs as it is shown, but publishes to the test server. What the
server receives, what the player says and which line runs are written to demo.json. Needs ffmpeg.
"""

import builtins
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import tgrtmp

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[2] / "tests"))

from rtmp_test_server import RtmpTestServer  # noqa: E402

FILES = {"movie.mp4": 30, "intro.mp4": 20, "news.mp4": 20, "clip.mp4": 6}
STEP = 0.1  # Seconds between two bars
CUT = {"drop": 6}  # When a program loses its connection


class Arrivals(list):
    """The messages of the server, with the time of each."""

    def __init__(self):
        super().__init__()
        self.times = []

    def append(self, message):
        # Sequence headers prepare the decoder, they are not frames
        if message[0] in (8, 9) and message[3][1] != 0:
            self.times.append((time.monotonic(), message[0]))
        super().append(message)


def record(name):
    source = (HERE.parent / "demo" / f"{name}.py").read_text(encoding="utf-8")
    server, players, lines, samples, logs = RtmpTestServer(), [], [], [], []
    server.media = Arrivals()
    begin = time.monotonic()
    done = threading.Event()

    def now():
        return round(time.monotonic() - begin, 2)

    def publish(*arguments, **options):
        players.append(real(*arguments, **options))
        return players[-1]

    def trace(frame, event, _):
        if frame.f_code.co_filename != name:
            return None
        if event == "line":
            lines.append([now(), frame.f_lineno])
        return trace

    def watch():
        while not done.wait(STEP / 2):
            if players:
                player = players[0]
                path = getattr(player._source, "name", "")
                samples.append([now(), round(player.position, 2), path, player._loops])

    def say(message):
        logs.append([now(), message])

    real = tgrtmp.publish
    with server:
        code = source.replace(
            "rtmps://dc4-1.rtmp.t.me/s/", f"rtmp://127.0.0.1:{server.port}/s/"
        )
        watcher = threading.Thread(target=watch)
        watcher.start()
        if name in CUT:
            threading.Timer(CUT[name], server.drop).start()
        tgrtmp.publish, printed = publish, builtins.print
        builtins.print = say
        sys.settrace(trace)
        try:
            exec(compile(code, name, "exec"), {"__name__": "__main__"})
        finally:
            sys.settrace(None)
            tgrtmp.publish, builtins.print = real, printed
            done.set()
            watcher.join()
    length = now()
    count = int(length / STEP) + 1
    video, audio = [0] * count, [0] * count
    for at, kind in server.media.times:
        index = min(count - 1, int((at - begin) / STEP))
        (video if kind == 9 else audio)[index] += 1
    kept = [s for i, s in enumerate(samples) if not i or s != samples[i - 1]]
    return {
        "duration": length,
        "lines": [
            line for i, line in enumerate(lines) if not i or line[1] != lines[i - 1][1]
        ],
        "video": video,
        "audio": audio,
        "samples": kept[::2],
        "connections": len(server.sessions),
        "logs": logs,
    }


def main():
    result = {}
    with tempfile.TemporaryDirectory() as folder:
        for index, (name, seconds) in enumerate(FILES.items()):
            subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=640x360:r=30:d={seconds}",
                 "-f", "lavfi", "-i", f"sine=f={300 + 100 * index}:d={seconds}", "-c:v", "libx264",
                 "-preset", "veryfast", "-pix_fmt", "yuv420p", "-g", "30", "-c:a", "aac", name],
                cwd=folder, check=True, timeout=60,
            )  # fmt: skip
        os.chdir(folder)
        for file in sorted(HERE.parent.joinpath("demo").glob("*.py")):
            result[file.stem] = record(file.stem)
            seen = result[file.stem]
            print(
                file.stem, seen["duration"], "s,", sum(seen["video"]), "video,", sum(seen["audio"]),
                "audio,", seen["connections"], "connections", *seen["logs"], sep=" ",
            )  # fmt: skip
        os.chdir("/")
    HERE.with_name("demo.json").write_text(
        json.dumps(result, separators=(",", ":")) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
