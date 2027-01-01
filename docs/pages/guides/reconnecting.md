---
description: What tgrtmp does when the connection to Telegram drops, how to notice it, and how to change the waiting times.
---

# Reconnecting

Connections drop. When that happens, tgrtmp connects again and the video goes on from where it was, without any code of yours.

The first try comes after one second. Each failed try doubles the wait, up to 30 seconds. After a connection that lasted 30 seconds or more, it starts again at one second.

## Know when it happens

```python
def changed(player, connected):
    print("Live" if connected else "Not connected")


player = tgrtmp.publish("movie.mp4", URL, KEY, on_connection=changed)
```

The function is called when the connection is up, when it is gone, and once more when you call `stop()`. The reason is in the `log`:

```text
The RTMP connection dropped (the server closed the connection); retrying in 1 seconds...
Connected to 127.0.0.1 in 43ms
```

`player.connected` says the same without a function.

Your function runs on a thread of the player, so keep it short. If it raises an error, the livestream goes on and the error goes to the `log`.

!!! warning "A wrong key is tried again too"
    When the server refuses the stream key, tgrtmp keeps trying, because the reason can pass, for example when an old connection is still open. `player.refused` has the reason, and `player.error` stays `None`. If a player never connects, [give up after a while](errors.md#a-player-that-never-connects).

## Change the waiting times

| Option | Default | What it does |
| --- | --- | --- |
| `reconnect_delay` | 1 second | The wait before the first try |
| `max_reconnect_delay` | 30 seconds | The longest wait between two tries |
| `connect_timeout` | 15 seconds | How long to wait for the connection |
| `command_timeout` | 10 seconds | How long to wait for each answer of the server |
| `send_timeout` | 15 seconds | A server that takes no data for so long counts as gone |

```python
tgrtmp.publish("movie.mp4", URL, KEY, reconnect_delay=0.5, max_reconnect_delay=10)
```

## Files and live sources

A file waits while there is no connection.

A live source is not read in the meantime, unless it has a [live window](live-window.md). With a window it is read all the time, and the video goes on where it was. Without one, it depends on the source whether it waits for you.
