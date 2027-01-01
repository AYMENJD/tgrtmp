---
description: Read the bitrate, delay, dropped frames and state of a Telegram livestream while it runs, and see if the upload is fast enough.
---

# Monitoring

## All numbers at once

```python
player.stats
```

```text
{'position': 8.01, 'paused': False, 'muted': False, 'connected': True, 'stopped': False,
 'loops': 0, 'bitrate_kbps': 7757.2, 'frames_sent': 584, 'video_frames_sent': 240,
 'bytes_sent': 7681763, 'frames_dropped': 1, 'window_bytes': None, 'av_skew_ms': 0,
 'backlog_ms': 0, 'send_blocked_ms': 63, 'error': None, 'refused': None}
```

Each of them is also a property of the [player](../reference/player.md), except `loops`. Reading them does not slow the livestream down, so once a second is fine.

## Is the upload fast enough?

`backlog_ms` says how late the oldest waiting frame is. Near zero is healthy. If it grows, the connection is slower than the video:

```python
if player.backlog_ms > 500:
    print("The upload is too slow")
```

When it stays at half a second or more for ten seconds, a warning goes to the `log`:

```text
warning: the connection is struggling to carry the stream (812ms of media backed up); it may stall
```

A lower bitrate helps, and [Files](files.md#a-good-file-for-a-livestream) has a command for that.

`bitrate_kbps` is what goes out now, over the last ten seconds. It is measured between the times you read it, so the first value is always zero.

## Is it still moving?

A livestream can be connected and still show the same picture, because the source has stopped. The position tells you:

```python
import time

last, since = player.position, time.monotonic()

while not player.stopped:
    time.sleep(5)
    if player.paused or player.position != last:
        last, since = player.position, time.monotonic()
    elif time.monotonic() - since > 30:
        print("Nothing new for 30 seconds")
```

## Use your own log

`log` takes any function, and gets one line of text at a time. It never contains the stream key:

```python
import logging

logger = logging.getLogger("livestream")

player = tgrtmp.publish("movie.mp4", URL, KEY, log=logger.info)
```

Lines about something you should look at start with `warning:` or `error:`.

## What the numbers mean

| Name | Meaning |
| --- | --- |
| `position` | Seconds into the current video |
| `loops` | How often a loop started again |
| `frames_sent`, `video_frames_sent`, `bytes_sent` | Totals since the start, over all connections |
| `frames_dropped` | Frames that were not sent, for example those before the first full picture |
| `window_bytes` | What waits in the [live window](live-window.md), or `None` |
| `av_skew_ms` | How far sound and picture are apart |
| `send_blocked_ms` | Time spent sending in total. It grows fast on a slow connection. |
