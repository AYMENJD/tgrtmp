---
description: Send another livestream, a web address, a pipe or anything FFmpeg can read to a Telegram livestream with Python.
---

# Live sources

A source does not have to be a file. Everything with a `read(size)` method that returns bytes works, as long as the bytes are TS, MKV or an MP4 that is made for streaming.

## A web address

```python
import urllib.request

import tgrtmp

source = urllib.request.urlopen("http://example.org/live.ts")
player = tgrtmp.publish(source, URL, KEY)
```

## Another livestream

[Streamlink](https://streamlink.github.io) opens the livestreams of many websites, and its streams can be read directly:

```python
import streamlink
import tgrtmp

streams = streamlink.streams("https://example.org/live")
source = streams["best"].open()

player = tgrtmp.publish(source, URL, KEY, buffer_size=48_000_000)
```

`buffer_size` keeps reading the source while Telegram is not connected or the player is paused. [Live window](live-window.md) explains it.

Only pass on what you are allowed to pass on.

## Anything FFmpeg can read

FFmpeg can write TS to a pipe, and tgrtmp reads it. Here an AVI file is published without converting it first:

```python
import subprocess

import tgrtmp

ffmpeg = subprocess.Popen(
    ["ffmpeg", "-v", "error", "-i", "input.avi", "-c", "copy", "-f", "mpegts", "pipe:1"],
    stdout=subprocess.PIPE,
)
player = tgrtmp.publish(ffmpeg.stdout, URL, KEY)
```

You do not need FFmpeg's `-re`. tgrtmp reads the pipe only as fast as the video plays, and FFmpeg waits.

If the codecs are wrong too, encode on the way. Then your machine has to be fast enough to do that in real time:

```python
command = [
    "ffmpeg", "-v", "error", "-i", "input.webm",
    "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-g", "60",
    "-c:a", "aac",
    "-f", "mpegts", "pipe:1",
]  # fmt: skip
```

### Start in the middle

`-ss` before `-i` skips the beginning, here ten minutes:

```python
["ffmpeg", "-v", "error", "-ss", "600", "-i", "movie.mp4", "-c", "copy", "-f", "mpegts", "pipe:1"]
```

With `-c copy` it starts at a full picture near that time.

## Pause a live source

Without a window, tgrtmp stops reading during a pause and later goes on where it stopped. What happens in between is up to the source. FFmpeg waits when its pipe is full, but a server on the internet may give up on you.

With a window the source is read all the time, so prefer it for sources from a network.

## When the source ends

The last picture stays, as with a file. A live source can not start again, but you can open a new one and put it on the same connection:

```python
def open_source():
    return streamlink.streams("https://example.org/live")["best"].open()


def again(player):
    player.add(open_source())


player = tgrtmp.publish(open_source(), URL, KEY, on_media_end=again)
```

If `open_source()` raises an error, the log says so and the last picture stays. A program that runs for weeks should then [try again](recipes.md#relay-a-livestream-around-the-clock).

## When the source fails

If `read()` raises an error, tgrtmp treats it like a lost connection: it connects again and reads again. `ValueError`, `TypeError` and `AttributeError` are different. They mean a mistake in the source, so the next one in the playlist plays, or the player ends.

Trying again does not help when the source is gone for good, and the player keeps trying. The [recipe](recipes.md#relay-a-livestream-around-the-clock) shows a source that ends when it fails, so that a new one can follow.

## Close it

You opened the source, so you close it. First stop the player, then the source:

```python
player.stop()
source.close()
```

For a pipe, end the process too, with `ffmpeg.kill()` and `ffmpeg.wait()`.
