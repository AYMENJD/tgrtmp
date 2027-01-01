---
description: Keep the last minutes of a live source in memory, so that a paused Telegram livestream goes on without a gap.
---

# Live window

Pause a live source, and it keeps producing. With `buffer_size` tgrtmp keeps what comes in:

```python
player = tgrtmp.publish(source, URL, KEY, buffer_size=48_000_000)
```

Now a thread reads the source all the time and puts the bytes into a window in memory. The player takes them from there.

```text
source ──► [ ░░░░████████████ ] ──► Telegram
             empty   waiting
```

After a pause the video goes on from the same place. From then on, it is as far behind the source as the pause was long.

## How big

The window is as long as its size divided by the bitrate:

| `buffer_size` | At 1.3 Mbit/s | At 2.5 Mbit/s | At 6 Mbit/s |
| --- | --- | --- | --- |
| 48 MB | 4.9 minutes | 2.6 minutes | 1.1 minutes |
| 192 MB | 19.7 minutes | 10.2 minutes | 4.3 minutes |

Memory is only used for what is waiting. `player.window_bytes` shows how much that is:

```python
player.window_bytes  # Bytes that wait, or None without a window
```

## When the pause is longer

The oldest bytes are thrown away, and the video goes on from the oldest that are left. The log says so:

```text
the pause outlived the rolling window (48000000 bytes); continuing from the buffered past
```

## Together with a playlist

Every live source in the [playlist](playlists.md) gets a window of its own when it starts to play. The window of the source before it is thrown away. Files in the same playlist are read without one.

## Without a window

`buffer_size=0` is the default. Then the source is only read while the player plays. Nothing extra is kept in memory and no thread is added.

Files do not need a window. They wait for you, so `buffer_size` has no effect on them.
