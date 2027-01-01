---
description: Short answers to common tasks with tgrtmp, such as a bot with buttons, a relay around the clock, and use with asyncio.
---

# Recipes

Whole programs to download are in the [examples](https://github.com/AYMENJD/tgrtmp/tree/main/examples) folder.

## Control a livestream from a bot

With [Pytdbot](https://github.com/pytdbot/client). Send `/live` to the bot, and it answers with buttons:

```python
{{ bot }}
```

## Relay a livestream around the clock

The source can end or fail at any time. This opens it again, on the same connection to Telegram:

```python
{{ relay }}
```

## Use it with asyncio

`publish()` returns at once, so you can call it in a coroutine. `stop()` can wait for the network, so run it in a thread. A callback runs on a thread of the player, and `call_soon_threadsafe()` brings it back to your loop:

```python
import asyncio

import tgrtmp


async def main():
    loop = asyncio.get_running_loop()
    ended = asyncio.Event()

    player = tgrtmp.publish(
        "movie.mp4",
        URL,
        KEY,
        on_media_end=lambda player: loop.call_soon_threadsafe(ended.set),
    )

    await ended.wait()
    await asyncio.sleep(2)  # The last frames
    await asyncio.to_thread(player.stop)


asyncio.run(main())
```

## Several channels

Every call is a livestream of its own, also with the same file:

```python
players = [
    tgrtmp.publish("movie.mp4", URL, key, loop=True) for key in (KEY_ONE, KEY_TWO)
]
```

[Performance](performance.md) shows what many of them cost.

## Play a folder

```python
from pathlib import Path

videos = sorted(Path("videos").glob("*.mp4"))
ready = [video for video in videos if not tgrtmp.needs_transcode(video)]

player = tgrtmp.publish(ready[0], URL, KEY, playlist=ready[1:] + ready[:1], loop="all")
```

The first video is added at the end of the list too, so that it [comes again](playlists.md#repeat-the-list).

## Show the length of a video

A player knows its position, and `ffprobe` knows the length:

```python
import subprocess

seconds = float(
    subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", "movie.mp4"]
    )
)  # fmt: skip

print(f"{player.position:.0f} of {seconds:.0f} seconds")
```

## Music with a still picture

A livestream needs a picture. FFmpeg makes a video from an image and a song:

```bash
ffmpeg -loop 1 -framerate 10 -i cover.jpg -i song.mp3 -shortest \
  -vf "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2" \
  -c:v libx264 -tune stillimage -g 20 -pix_fmt yuv420p -c:a aac output.mp4
```

## Stop with Ctrl+C

```python
try:
    while not player.stopped:
        time.sleep(1)
except KeyboardInterrupt:
    player.stop()
```
