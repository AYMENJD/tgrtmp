---
description: Publish a video file to a Telegram livestream with a few lines of Python, then pause it, mute it and stop it.
---

# Quickstart

You need two things:

- **A server URL and a stream key.** Telegram shows both when you [start a livestream with another app](https://telegram.org/blog/downloads-attachments-streaming#live-streaming-with-other-apps).
- **A video** as MP4, MOV, MKV or TS, with H.264 pictures and AAC sound. Most MP4 files are like that, and [Files](../guides/files.md) helps with the others.

## Go live

```python
import time

import tgrtmp

player = tgrtmp.publish(
    "movie.mp4",
    "rtmps://dc4-1.rtmp.t.me/s/",
    "YOUR_STREAM_KEY",
    log=print,
)

while not player.stopped:
    time.sleep(1)
```

`publish()` returns at once, and the video plays in the background at its normal speed. The loop at the end keeps the program alive: when the program ends, the livestream ends with it.

`log=print` tells you what happens, such as `Connected to`, `The source ended` and every [warning](../guides/errors.md#warnings).

!!! warning "Keep the key secret"
    Whoever has the stream key can publish to your livestream. Keep it out of your code, for example in an environment variable. tgrtmp does not write it to the log.

## Control it

`publish()` gives you a [`Player`](../reference/player.md). It works like the player on your screen, only that everybody watches:

```python
player.pause()  # Viewers see a still picture
player.play()  # It goes on from the same place
player.mute()  # The picture goes on without sound
player.unmute()

player.position  # Seconds into the video
player.stop()  # Ends the livestream
```

You can call these from any thread, and in a bot from any handler. [Player](../guides/player.md) has the rest.

## When the video ends

The last picture stays, and the livestream stays up until you call `player.stop()`. That gives you time to play something else:

```python
player.play_next("another.mp4")
player.next()
```

Or give the plan at the start:

```python
tgrtmp.publish("movie.mp4", URL, KEY, loop=True)  # Again and again
tgrtmp.publish("intro.mp4", URL, KEY, playlist=["movie.mp4", "news.mp4"])
```

## When the connection drops

There is nothing to write for that. tgrtmp connects again and goes on from where the video was. [Reconnecting](../guides/reconnecting.md) shows how to notice it.

## Next

- [How it works](how-it-works.md) explains what happens between your file and the viewer.
- [Live sources](../guides/live-sources.md) shows how to pass on another livestream.
- [Guides](../guides/index.md) are sorted by what you want to do.
- [API reference](../reference/index.md) lists every function and option.
