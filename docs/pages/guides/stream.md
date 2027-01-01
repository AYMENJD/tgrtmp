---
description: Publish one video to a Telegram livestream with a single call that returns when the video is over.
---

# Scripts

`stream()` publishes one video and returns when it is over. That suits a script, a cron job or a process of its own:

```python
import tgrtmp

tgrtmp.stream("movie.mp4", URL, KEY, log=print)
```

It [connects again](reconnecting.md) after a drop, like `publish()`. There is no player, so there are no pause, no loop and no playlist. At the end it sends the last frames, closes the connection and returns.

## Several videos

One after the other, each with a connection of its own:

```python
for path in ("intro.mp4", "movie.mp4"):
    tgrtmp.stream(path, URL, KEY)
```

To stay on one connection, use a [playlist](playlists.md).

## Stop early

`stop` is a function that is asked again and again. When it returns `True`, the livestream ends:

```python
import time

end = time.monotonic() + 60

tgrtmp.stream("movie.mp4", URL, KEY, stop=lambda: time.monotonic() > end)
```

With a `threading.Event`, another thread can end it:

```python
stopped = threading.Event()

tgrtmp.stream("movie.mp4", URL, KEY, stop=stopped.is_set)
```

## Errors

If the source can not be published, `stream()` raises [`SourceError`](../reference/publish.md#sourceerror):

```python
try:
    tgrtmp.stream("movie.avi", URL, KEY)
except tgrtmp.SourceError as error:
    print("Convert it first:", error)
```

A lost connection or a refused key does not raise, it is tried again. Use `stop` to give up.

## More kinds of sources

Besides paths, files and [live sources](live-sources.md), `stream()` takes anything that gives bytes piece by piece:

```python
def pieces():
    with open("movie.ts", "rb") as file:
        while piece := file.read(65536):
            yield piece


tgrtmp.stream(pieces(), URL, KEY)
```

A function without arguments works too. It returns the next bytes, and `b""` at the end.

## What was sent

It returns the [`Publisher`](../reference/low-level.md#publisher), which has the totals:

```python
result = tgrtmp.stream("movie.mp4", URL, KEY)

print(result.video_frames_sent, result.bytes_sent)
```
