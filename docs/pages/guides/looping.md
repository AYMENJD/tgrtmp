---
description: Turn a video file into a Telegram livestream that never ends, on one connection and without a gap between the rounds.
---

# Looping

```python
player = tgrtmp.publish("movie.mp4", URL, KEY, loop=True)
```

When the file ends, it starts again on the same connection. The time of the livestream goes on, so the server sees one long video. In our test the longest gap between two pictures, over the seam, was 45 ms.

`loop="all"` repeats a [playlist](playlists.md#repeat-the-list) instead.

## Count the rounds

```python
player.stats["loops"]  # How often it started again
player.position  # The place in this round
```

`on_media_end` is not called between the rounds of `loop=True`.

## Stop after this round

`player.loop` can be changed at any time, and counts from the next end of the file:

```python
player.loop = False  # Play to the end, then hold the last picture
player.loop = True  # Repeat again
```

## Run it for weeks

A small program is enough, if something starts it again after a reboot:

```python
import os
import sys
import time

import tgrtmp

player = tgrtmp.publish(
    "channel.mp4",
    os.environ["RTMP_URL"],
    os.environ["RTMP_KEY"],
    loop=True,
    log=lambda text: print(text, flush=True),
)

while not player.stopped:
    time.sleep(1)

sys.exit(player.error)
```

With systemd, that is a service with `Restart=always`:

```ini
[Unit]
After=network-online.target
Wants=network-online.target

[Service]
ExecStart=/usr/bin/python3 /opt/channel/channel.py
WorkingDirectory=/opt/channel
EnvironmentFile=/opt/channel/secrets
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

A lost connection does not end the program, because [tgrtmp connects again](reconnecting.md) by itself.

## What can not loop

A live source can not start again, so `loop=True` has no effect there. When the source ends, the log says that it can not loop and the last picture stays. [Live sources](live-sources.md#when-the-source-ends) shows what to do instead.

`loop=True` together with a playlist raises `ValueError`, because the list would never play.
