---
description: What can go wrong with a Telegram livestream, which problems tgrtmp solves itself, and how to answer the others.
---

# Errors

| What happens | What tgrtmp does | What you do |
| --- | --- | --- |
| The connection drops | [Connects again](reconnecting.md) | Nothing |
| The server refuses the key | Tries again and again, with the reason in `player.refused` | Get a new key |
| The file can not be published | The player ends, with the reason in `player.error` | [Convert it](files.md#convert-a-file) |
| The sound can not be published | The video goes on without it | [Convert the sound](files.md#convert-a-file) |
| A file of the playlist is missing or can not be published | [Skips it](playlists.md#when-a-file-does-not-work) | Nothing |
| A call makes no sense, such as `loop=True` with a playlist | Raises `ValueError` at once | Correct the call |

## A file that can not be published

`publish()` returns before the file is looked at, so there is nothing to catch. Look at the player:

```python
player = tgrtmp.publish("movie.avi", URL, KEY)

while not player.stopped:
    time.sleep(1)

if player.error:
    print("It ended:", player.error)
```

```text
It ended: Unsupported stream: only MPEG-TS, MP4 (faststart/fragmented) and MKV/WebM with H.264 video and AAC audio can be published
```

Only a file that does not exist raises `FileNotFoundError` from `publish()` itself.

[`stream()`](stream.md) waits until the end, so there the same problem raises [`SourceError`](../reference/publish.md#sourceerror).

## A player that never connects

`connected` stays `False`, and `error` stays `None` because the player is still trying. `player.refused` tells the two reasons apart. It has the answer of the server when it did not take the stream, which is what a wrong key looks like. It is `None` when the server can not be reached. Decide how long to wait:

```python
import time


def wait_until_live(player, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not player.stopped:
        if player.connected:
            return True
        time.sleep(0.1)
    return False


if not wait_until_live(player, 20):
    print("Could not go live:", player.refused or "no connection")
    player.stop()
```

The `log` says it as well:

```text
The RTMP server refused the stream: NetStream.Publish.BadName already in use. Is the stream key right, and is nothing else using it? Retrying in 1 seconds...
```

## Warnings

A warning goes to the `log`, starts with `warning:`, and does not stop anything. `player.warnings` counts them.

| Warning | What to do |
| --- | --- |
| `The … video will look …% too wide` or `too tall` | [Add black bars](files.md#the-shape-of-the-picture) |
| `The sound of the … file (…) is not AAC` or `The stream's audio codec is not AAC` | [Convert the sound](files.md#convert-a-file) |
| `The stream's keyframes carry no SPS/PPS parameter sets` | Pass it through FFmpeg with `-c copy`, into TS or MKV |
| `No video keyframe with its parameter sets within wait_video_ms` | The source needs more full pictures, for example with `-g 60` |
| `the connection is struggling to carry the stream` | [Use a lower bitrate](monitoring.md#is-the-upload-fast-enough) |
| `the source cannot loop` | [Open the source again](live-sources.md#when-the-source-ends) |

## Viewers hear sound but see no picture

This can happen when the video does not start together with the sound. Look for a warning about keyframes in the `log`. For a live source with few full pictures, a longer `wait_video_ms` holds the sound back for longer:

```python
tgrtmp.publish(source, URL, KEY, wait_video_ms=6000)
```

## Calls after the end

A player that has ended can not be used again. `play_next()` raises `RuntimeError`, `next()` too if something waits, and `pause()` or `stop()` do nothing. Call `publish()` for a new one.
