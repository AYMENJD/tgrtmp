---
description: Play several videos in one Telegram livestream, skip between them, and change the list while it is live.
---

# Playlists

Give the first video, and what comes after it:

```python
player = tgrtmp.publish(
    "intro.mp4", URL, KEY, playlist=["movie.mp4", "news.mp4"]
)
```

They play one after the other on the same connection. An item can be a path, an open file or a [live source](live-sources.md).

## Change it while it is live

```python
player.next()  # Leave this video and start the next one
player.has_next()  # Whether next() has something to start

player.add("late.mp4")  # At the end of the list
player.play_next("breaking.mp4")  # Right after the current video

player.move(2, 1)  # From place 2 to place 1
player.remove(2)  # Take out what is at place 2
player.remove_next()  # Take out what would play next
player.clear()  # Take out everything that waits
```

`next()` returns `False` when nothing waits, and the current video goes on. The item that is playing can not be moved or removed. That raises `ValueError`.

To switch to a video right now, put it first and skip to it:

```python
player.play_next("breaking.mp4")
player.next()
```

## See the list

```python
player.playlist.items  # ['movie.mp4', 'news.mp4']
player.playlist.index  # Which of them is playing
len(player.playlist)
```

The first video, `intro.mp4` in this example, is not one of the items. `index` is `None` while it plays.

## Add the next one at the last moment

Without a loop, the last picture stays when the list is over. `on_media_end` is called for every video that was played to its end, and can add another one:

```python
def finished(player):
    if not player.has_next():
        player.add(pick_a_video())


player = tgrtmp.publish("first.mp4", URL, KEY, on_media_end=finished)
```

It is not called for a video that you left with `next()`.

## Repeat the list

```python
tgrtmp.publish("a.mp4", URL, KEY, playlist=["b.mp4", "c.mp4"], loop="all")
```

The items repeat, and the first video does not, because it is not one of them: this plays a, b, c, b, c and so on. To repeat all three, put `a.mp4` into the list too:

```python
tgrtmp.publish("a.mp4", URL, KEY, playlist=["b.mp4", "c.mp4", "a.mp4"], loop="all")
```

## When a file does not work

A file that is missing or can not be published is skipped, and the next one plays. The log says why:

```text
error: skipping a queued media: [Errno 2] No such file or directory: 'gone.mp4'
```

`on_media_end` is called for it too, so the example above adds another video. When nothing is left, the last picture stays. Only when not one of the videos works does the player end, with the reason in `player.error`.

A video whose sound can not be published is not skipped. It plays without sound. To find both kinds early, [ask before you add them](files.md#ask-before-you-publish):

```python
if not tgrtmp.needs_transcode(path):
    player.add(path)
```

## Files of different sizes

When the next video has another size, the server is told about it and the connection stays. How each Telegram app shows such a change was not tested. To be safe, convert the videos to one size, such as 1280x720.
