---
description: Control a running Telegram livestream from Python. Pause, mute, position, stop, and what viewers see each time.
---

# Player

[`publish()`](../reference/publish.md#publish) returns a [`Player`](../reference/player.md) that is already running:

```python
player = tgrtmp.publish("movie.mp4", URL, KEY)
```

| Call | What viewers get |
| --- | --- |
| `player.pause()` | A still picture without sound |
| `player.play()` | The video goes on from the same place |
| `player.mute()` | The picture goes on without sound |
| `player.unmute()` | The sound comes back |
| `player.next()` | The next video of the [playlist](playlists.md) |
| `player.stop()` | The livestream ends |

Every call can be made from any thread, before the connection is up and after it is lost.

## Pause

While a file is paused, tgrtmp sends the last full picture again once a second. So the livestream stays up, however long the pause is, and the position does not move:

```python
player.pause()

player.paused  # True
player.position  # Does not change
```

`freeze_interval` changes the time between two of these pictures:

```python
tgrtmp.publish("movie.mp4", URL, KEY, freeze_interval=2.0)
```

A live source does not wait for you. [Live window](live-window.md) shows how a pause works there.

## Position

`player.position` is the time in the current video, in seconds. It starts at zero again with every item of a playlist and every round of a loop.

A frame is prepared up to a second before it is sent, so the position is up to a second ahead of what was sent. Telegram and the app of the viewer add their own delay.

There is no call to jump to another place. To start later in a file, let [FFmpeg skip the beginning](live-sources.md#start-in-the-middle).

## State

| Property | What it says |
| --- | --- |
| `connected` | The server is connected right now |
| `paused`, `muted` | What you asked for |
| `stopped` | It is over, by `stop()` or by an error |
| `error` | What ended it, as text, or `None` |
| `refused` | Why the server did not take the stream at the last try, or `None` |

A video that has ended is not `stopped`. Its last picture stays until you play something else or call `stop()`. To react to the end of a video, pass a function:

```python
def finished(player):
    print("The video is over")


player = tgrtmp.publish("movie.mp4", URL, KEY, on_media_end=finished)
```

It is called when the file was read to its end. The last second is still on its way then, so wait a moment before you stop the player:

```python
import threading

ended = threading.Event()
player = tgrtmp.publish(
    "movie.mp4", URL, KEY, on_media_end=lambda player: ended.set()
)

ended.wait()
time.sleep(2)  # The last frames
player.stop()
```

To publish one video and stop exactly at its end, [`stream()`](stream.md) is simpler.

## Stop

`stop()` closes the connection and waits until the threads are done. That is quick, also while the player is still connecting. Two things can make it wait: a `read()` of your source that does not return, and looking up the name of the server without a working network.

A player that has stopped stays stopped. Call `publish()` again for a new livestream.
