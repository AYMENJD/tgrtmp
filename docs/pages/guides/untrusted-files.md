---
description: Publish videos that strangers send you. What tgrtmp checks, which limits it has, and what is left for you to do.
---

# Untrusted files

A bot that publishes what its users send opens files that somebody may have built to break it. tgrtmp reads such files with care, and a few things are up to you.

## What tgrtmp does

The readers for MP4, MKV and TS check the sizes and positions that a file claims before they use them. There is also a limit for what one file can make tgrtmp keep in memory:

| What | Limit |
| --- | --- |
| The index of an MP4 | 128 MB, and about 8 million frames |
| One frame | 8 MB |
| Frames that wait to be sent | 64 MB |

A damaged file ends in [an error](errors.md), or the damaged part is skipped. The test suite has files that claim too much, end too early or never end, and makes sure that each one is handled.

No program is free of mistakes. If a crash of your bot would be expensive, publish in a separate process, as below.

## What is left for you

**Never publish a text as a source.** `publish()` opens a `str` as a path on your machine. A message such as `/etc/passwd` or `../other-user/video.mp4` is a path as well, so only pass paths that your program made.

**Check the file first.** [`needs_transcode()`](files.md#ask-before-you-publish) reads only the start of the file and says whether it can be published:

```python
try:
    ready = not tgrtmp.needs_transcode(path)
except OSError:
    ready = False
```

In a [playlist](playlists.md#when-a-file-does-not-work) a file that can not be published is skipped.

**Limit FFmpeg.** If you convert files of your users, FFmpeg opens them too. Give it a time limit:

```python
subprocess.run(
    ["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", path, "-c:v", "libx264",
     "-pix_fmt", "yuv420p", "-c:a", "aac", "ready.mp4"],
    timeout=600, check=True,
)  # fmt: skip
```

**Look at the content.** Nobody checks what the pictures show. That is up to you.

## A process of its own

A small program can publish one file. Your bot starts it and can stop it, and whatever happens in there does not touch the bot:

```python
# publish.py
import os
import sys

import tgrtmp

tgrtmp.stream(sys.argv[1], os.environ["RTMP_URL"], os.environ["RTMP_KEY"])
```

```python
import subprocess
import sys

process = subprocess.Popen([sys.executable, "publish.py", path])

process.poll()  # None while it runs, then its exit code
process.terminate()  # Ends the livestream
```

The key goes through the environment, because other users of the machine can see the arguments of a program.

## The connection

With `rtmps://`, tgrtmp checks the certificate of the server and that it belongs to its name. `verify_tls=False` turns both off, so only use it for a server of your own.
