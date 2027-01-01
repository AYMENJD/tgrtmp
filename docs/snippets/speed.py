"""Measure what a livestream costs: python docs/snippets/speed.py

It publishes one file to the test server, which runs in a process of its own on this machine, with
tgrtmp and with `ffmpeg -re -c copy`. The processor time and the memory of the publisher go to
speed.json. The file is 720p with 30 frames and about 2.5 Mbit in a second.
"""

import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import tgrtmp

HERE = Path(__file__).resolve()
CHANNELS = (1, 10, 25)
WARM, MEASURE = 4, 15  # Seconds
TICK = os.sysconf("SC_CLK_TCK")
SERVER = f"""
import sys, time
sys.path.insert(0, {str(HERE.parents[2] / "tests")!r})
from rtmp_test_server import RtmpTestServer
class Nothing(list):
    def append(self, message): pass
servers = [RtmpTestServer() for _ in range({max(CHANNELS)})]  # One serves one connection
for server in servers:
    server.media = Nothing()
    server.__enter__()
print(*[server.port for server in servers], flush=True)
sys.stdin.read()
"""


def used(pid):
    """Processor seconds and resident bytes of a process."""
    with open(f"/proc/{pid}/stat") as file:
        fields = file.read().rsplit(")", 1)[1].split()
    with open(f"/proc/{pid}/status") as file:
        resident = next(line for line in file if line.startswith("VmRSS")).split()[1]
    return (int(fields[11]) + int(fields[12])) / TICK, int(resident) * 1024


def sample(pids):
    readings = [used(pid) for pid in pids]
    return sum(r[0] for r in readings), sum(r[1] for r in readings)


def measure(commands, folder):
    running = [
        subprocess.Popen(
            command,
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        for command in commands
    ]
    try:
        time.sleep(WARM)
        before, _ = sample([p.pid for p in running])
        time.sleep(MEASURE)
        after, memory = sample([p.pid for p in running])
        if any(p.poll() is not None for p in running):
            sys.exit("A publisher ended too early")
        said = b""
        if "publish" in commands[0]:
            said = running[0].communicate(timeout=30)[0]
    finally:
        for process in running:
            process.kill()
            process.wait()
    return (after - before) / MEASURE * 100, memory / 1e6, said


def publish(name, *ports):
    """What one measured process does. It ends by itself after the measurement."""
    players = [
        tgrtmp.publish(name, f"rtmp://127.0.0.1:{port}/s/", "key") for port in ports
    ]
    time.sleep(WARM + MEASURE + 3)
    fewest = min(p.video_frames_sent for p in players)
    print(json.dumps([sum(p.frames_dropped for p in players), fewest]), flush=True)
    for player in players:
        player.stop()


def main():
    rows = []
    with tempfile.TemporaryDirectory() as folder:
        for name in ("video.mp4", "video.ts"):
            subprocess.run(
                ["ffmpeg", "-v", "error", "-threads", "4", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=30",
                 "-f", "lavfi", "-i", "sine=d=30", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                 "-b:v", "2400k", "-maxrate", "2400k", "-bufsize", "2400k", "-g", "60", "-c:a", "aac", "-b:a", "128k", name],
                cwd=folder, check=True, timeout=90,
            )  # fmt: skip
        size = Path(folder, "video.mp4").stat().st_size * 8 / 30 / 1e6
        server = subprocess.Popen(
            [sys.executable, "-P", "-c", SERVER],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        )
        try:
            ports = server.stdout.readline().decode().split()
            bare = subprocess.Popen(
                [sys.executable, "-P", "-c", "import tgrtmp, time; time.sleep(9)"]
            )
            time.sleep(1.5)
            python = used(bare.pid)[1] / 1e6
            bare.kill()
            bare.wait()
            for name in ("video.mp4", "video.ts"):
                for channels in CHANNELS:
                    cpu, memory, said = measure(
                        [[sys.executable, "-P", str(HERE), "publish", name, *ports[:channels]]],
                        folder,
                    )  # fmt: skip
                    dropped, fewest = json.loads(said)
                    if dropped or fewest < 30 * (WARM + MEASURE):
                        sys.exit(f"Not every channel was published: {said}")
                    rows.append(
                        ["tgrtmp", name[6:], channels, round(cpu, 2), round(memory)]
                    )
                    print(*rows[-1], "fewest video frames", fewest, flush=True)
            for name in ("video.mp4", "video.ts"):
                for channels in CHANNELS[:2]:
                    cpu, memory, _ = measure(
                        [
                            ["ffmpeg", "-v", "error", "-re", "-i", name, "-c", "copy", "-f", "flv",
                             f"rtmp://127.0.0.1:{port}/s/key"]
                            for port in ports[:channels]
                        ],
                        folder,
                    )  # fmt: skip
                    rows.append(
                        ["ffmpeg", name[6:], channels, round(cpu, 2), round(memory)]
                    )
                    print(*rows[-1], flush=True)
        finally:
            server.kill()
            server.wait()
    with open("/proc/cpuinfo") as file:
        processor = next(line for line in file if "model name" in line).split(":")[1]
    ffmpeg = subprocess.run(
        ["ffmpeg", "-version"], capture_output=True, text=True
    ).stdout
    HERE.with_name("speed.json").write_text(
        json.dumps(
            {
                "machine": processor.strip(),
                "python": platform.python_version(),
                "tgrtmp": tgrtmp.__version__,
                "ffmpeg": ffmpeg.split()[2],
                "mbit": round(size, 1),
                "bare": round(python),
                "rows": rows,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    publish(*sys.argv[2:]) if sys.argv[1:2] == ["publish"] else main()
