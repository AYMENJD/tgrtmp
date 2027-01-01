---
description: Measured processor time and memory of tgrtmp for one and many livestreams, compared with FFmpeg, and how it was measured.
---

# Performance

{{ speed_table }}

Processor time is in percent of one core. Memory is that of the whole process, and Python with tgrtmp loaded needs {{ bare }} MB before anything is published.

## How it was measured

Version {{ measured_version }} with Python {{ measured_python }} on {{ machine }}, a laptop with WSL. The video is 720p with 30 pictures per second and {{ mbit }} Mbit/s, with AAC sound.

All channels published it in real time to a test server on the same machine. After four seconds, the processor time and the memory of the publisher were read for 15 seconds. The server ran in a process of its own and is not counted. A run only counts if no channel dropped a frame.

tgrtmp ran all channels in one Python process. For `ffmpeg`, each channel was a process of its own, as that is the usual way, with a build of October 2025. So with ten channels a part of the difference is the memory of ten processes.

It was one run of each. Small differences, such as between MP4 and TS, can be chance.

The connection was RTMP without encryption. `rtmps://`, which Telegram uses, adds the work of encrypting to both.

## Measure your machine

The [script](https://github.com/AYMENJD/tgrtmp/blob/main/docs/snippets/speed.py) is in the repository. It needs Linux, FFmpeg and a clone:

```bash
python docs/snippets/speed.py
```

## Why it is cheap

- **Nothing is encoded.** The frames are taken out of one container and put into another.
- **It is C++.** Python starts and controls the livestream, and does not touch the frames.
- **It waits.** A frame is sent when it is due, and until then the threads sleep.

## What a livestream needs

- **Upload:** The bitrate of the video, for every channel. {{ channels }} channels of {{ mbit }} Mbit/s need 62.5 Mbit/s all the time.
- **Processor:** Next to nothing. If you encode on the way with FFmpeg, that is where the time goes.
- **Disk:** The file is read in small pieces while it plays.
