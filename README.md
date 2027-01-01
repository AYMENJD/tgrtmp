<div align="center">

[![tgrtmp, video to Telegram livestreams from Python](https://raw.githubusercontent.com/AYMENJD/tgrtmp/main/docs/pages/assets/brand/readme.svg)](https://tgrtmp.pages.dev)
[![Buy me a cup of Gram](https://raw.githubusercontent.com/AYMENJD/tgrtmp/main/docs/pages/assets/brand/readme-button.svg)](https://cupofgram.pages.dev/donate?a=UQCeySURtYxvqF2jNXlsFrXuTEqPjJhGx8uoev6tUbD_HELL&n=AYMEN&t=3&c=You+deserve+a+Cup+of+Gram+for+tgrtmp%21)

[![Version](https://img.shields.io/pypi/v/tgrtmp?style=flat&labelColor=160f2e&color=8b6cff&logo=pypi&logoColor=white)](https://pypi.org/project/tgrtmp)
[![Python versions](https://img.shields.io/pypi/pyversions/tgrtmp?style=flat&labelColor=160f2e&color=8b6cff&logo=python&logoColor=white&label=Python)](https://pypi.org/project/tgrtmp)
[![Downloads](https://img.shields.io/pepy/dt/tgrtmp?style=flat&labelColor=160f2e&color=8b6cff&logo=pypi&logoColor=white)](https://pypi.org/project/tgrtmp)
[![Documentation](https://img.shields.io/badge/Documentation-8b6cff?style=flat)](https://tgrtmp.pages.dev)

</div>

tgrtmp publishes video to **Telegram livestreams** from **Python**. Give it a file or a live source, and control it like a player while people watch.

## Features

- **Easy**: One call starts the livestream, and it runs in the background
- **Lightweight**: 25 channels take 11% of one laptop core and 46 MB of memory
- **No encoding**: H.264 pictures and AAC sound go out as they are, from MP4, MOV, MKV and TS
- **A real player**: Pause, play, mute, skip and stop, from any thread
- **Playlists**: Add, move and remove videos while live, all on one connection
- **Endless**: Loop one video or the whole list, and the livestream does not start again
- **Live sources**: Pass on another livestream, or whatever FFmpeg can read
- **Reconnects**: A lost connection comes back by itself, and a file goes on from where it was

## Requirements

- Python 3.10+
- A C++ compiler and the development files of OpenSSL
- The server URL and stream key of a [Telegram livestream](https://telegram.org/blog/downloads-attachments-streaming#live-streaming-with-other-apps)

## Installation

You can install tgrtmp using pip:

```bash
pip install --upgrade tgrtmp
```

pip builds it on your machine. [Installation](https://tgrtmp.pages.dev/getting-started/installation/) has the command that gets the compiler and OpenSSL on your system.

## Quick start

```python
import time

import tgrtmp

player = tgrtmp.publish(
    "movie.mp4",
    "rtmps://dc4-1.rtmp.t.me/s/",
    "YOUR_STREAM_KEY",
    log=print,
)

# The livestream ends with your program, so keep it alive
while not player.stopped:
    time.sleep(1)
```

When the video ends, its last picture stays and the livestream stays up until you stop it.

> Not sure about a file? `tgrtmp.needs_transcode("clip.mkv")` looks at it, and [Files](https://tgrtmp.pages.dev/guides/files/) has the FFmpeg command that converts it.

## Control it

```python
player.pause()  # Viewers see a still picture
player.play()  # It goes on from the same place
player.mute()
player.unmute()

player.add("next.mp4")  # Play this one after it
player.next()  # Or right now

player.position  # Seconds into the video
player.stop()
```

## A channel that never ends

```python
tgrtmp.publish("movie.mp4", URL, KEY, loop=True)

# Or a whole list, again and again
tgrtmp.publish("one.mp4", URL, KEY, playlist=["two.mp4", "three.mp4"], loop="all")
```

## Pass on a livestream

Anything with a `read(size)` method is a source. This uses [Streamlink](https://streamlink.github.io), which you install with `pip install streamlink`:

```python
import streamlink

source = streamlink.streams("https://example.org/live")["best"].open()
player = tgrtmp.publish(source, URL, KEY)
```

It has to be H.264 and AAC too. For a relay that runs day and night, use [this recipe](https://tgrtmp.pages.dev/guides/recipes/#relay-a-livestream-around-the-clock): it opens the source again when it ends or fails.

## More examples

| Example | What it does |
| --- | --- |
| [interactive_player.py](https://github.com/AYMENJD/tgrtmp/blob/main/examples/interactive_player.py) | Controls a livestream from the keyboard |
| [playlist.py](https://github.com/AYMENJD/tgrtmp/blob/main/examples/playlist.py) | Plays several videos on one connection |
| [live_relay.py](https://github.com/AYMENJD/tgrtmp/blob/main/examples/live_relay.py) | Passes on a livestream with a rolling window |
| [lowlevel_manual.py](https://github.com/AYMENJD/tgrtmp/blob/main/examples/lowlevel_manual.py) | Uses the parts below the player |
| [Telegram bot](https://tgrtmp.pages.dev/guides/recipes/#control-a-livestream-from-a-bot) | Has buttons for pause, next and stop |

The [documentation](https://tgrtmp.pages.dev) has guides for all of it, [recipes](https://tgrtmp.pages.dev/guides/recipes/) and the [API reference](https://tgrtmp.pages.dev/reference/).

## Speed

Processor time in percent of one core, and memory, while MP4 files of 720p and 2.5 Mbit/s are published:

| Channels | tgrtmp | FFmpeg with `-c copy` |
| --- | --- | --- |
| 1 | 0.9%, 23 MB | 1.5%, 29 MB |
| 10 | 4.4%, 32 MB | 10.1%, 287 MB |
| 25 | 10.7%, 46 MB | not measured |

tgrtmp runs all channels in one process, FFmpeg needs one for each. Measured on an Intel Core i5-12450H laptop against a local server without encryption. [How it was measured](https://tgrtmp.pages.dev/guides/performance/).

## Thanks to

- You for viewing or using this project.

- [MadelineProto](https://github.com/danog/MadelineProto) for documenting the RTMP behavior of Telegram's servers.

## License

MIT [License](https://github.com/AYMENJD/tgrtmp/blob/main/LICENSE)
