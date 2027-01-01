"""Check which files can be published, and the ffmpeg command for the others: python docs/snippets/files.py

It makes a short file of every kind, prepares it with the command that the docs show, publishes it
to the test server and looks at what arrives. What passed goes to files.json next to this file.
"""

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import tgrtmp

HERE = Path(__file__)
sys.path.insert(0, str(HERE.parents[2] / "tests"))

from rtmp_test_server import RtmpTestServer  # noqa: E402

CONTAINERS = ("mp4", "mkv", "ts", "mov", "webm", "avi", "flv")
VIDEO = {
    "H.264": ("libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"),
    "H.265": ("libx265", "-preset", "ultrafast", "-x265-params", "log-level=none"),
    "VP9": ("libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8"),
    "AV1": ("libsvtav1", "-preset", "12"),
}
AUDIO = {
    "AAC": ("-c:a", "aac"),
    "MP3": ("-c:a", "libmp3lame"),
    "Opus": ("-c:a", "libopus"),
    "AC-3": ("-c:a", "ac3"),
    "none": ("-an",),
}


def command(container, video, audio):
    """What makes such a file ready. Empty when it already is."""
    if video == "H.264" and audio in ("AAC", "none"):
        if container in ("mp4", "mov", "mkv", "ts"):
            return ""
        return f"ffmpeg -i input.{container} -c copy output.mp4"
    parts = "-c:v copy" if video == "H.264" else "-c:v libx264 -pix_fmt yuv420p"
    if audio != "none":
        parts += " -c:a copy" if audio == "AAC" else " -c:a aac"
    return f"ffmpeg -i input.{container} {parts} output.mp4"


def run(arguments, folder):
    done = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-threads", "2", *arguments],
        cwd=folder,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=60,
    )
    return done.returncode == 0


def arrives(path, sound):
    """Whether the server gets the picture, and the sound if the file has any."""
    with RtmpTestServer() as server:
        player = tgrtmp.publish(path, f"rtmp://127.0.0.1:{server.port}/s/", "KEY")
        until = time.monotonic() + 5
        got = set()
        while time.monotonic() < until and not player.stopped:
            got = {message[0] for message in list(server.media)}
            if got >= ({8, 9} if sound else {9}):
                break
            time.sleep(0.02)
        warnings = player.warnings
        player.stop()
    return got >= ({8, 9} if sound else {9}) and not warnings


def main():
    known = {}
    with tempfile.TemporaryDirectory() as folder:
        for container in CONTAINERS:
            for video, encoder in VIDEO.items():
                if container == "ts" and video in ("VP9", "AV1"):
                    continue  # ffmpeg writes such a file, but nothing can read it
                for audio, sound in AUDIO.items():
                    source = f"input.{container}"
                    if not run(
                        ("-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=1",
                         "-f", "lavfi", "-i", "sine=d=1", "-c:v", *encoder, *sound,
                         "-strict", "-2", source),
                        folder,
                    ):  # fmt: skip
                        continue  # This container does not hold it
                    name = f"{container}/{video}/{audio}"
                    fix = command(container, video, audio)
                    ready = Path(folder, "output.mp4" if fix else source)
                    if fix and not run(fix.split()[1:], folder):
                        print(f"{name:20} the command FAILED", flush=True)
                        continue
                    if tgrtmp.needs_transcode(ready) or not arrives(
                        ready, audio != "none"
                    ):
                        print(f"{name:20} FAILED", flush=True)
                        continue
                    known[name] = fix
                    print(f"{name:20} {fix or 'as it is'}", flush=True)
    HERE.with_name("files.json").write_text(
        json.dumps(known, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
