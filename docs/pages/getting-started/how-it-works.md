---
description: What tgrtmp does between a file and a Telegram livestream, why it is cheap, and where the work runs.
---

# How it works

## From file to livestream

1. **Read.** The file is read in pieces of 16 KB, only as fast as it plays.
2. **Take apart.** The container, such as MP4, is opened, and the encoded pictures and pieces of sound are taken out.
3. **Wait.** Each frame waits until it is due. Up to one second is prepared in advance.
4. **Send.** The frames are packed for RTMP and go to Telegram, encrypted when the URL starts with `rtmps://`.

The pictures are never decoded. What your encoder made is what Telegram gets, with the same quality and the same bitrate. That is why a stream needs [so little processor time](../guides/performance.md), and why a file with other codecs has to be [converted before](../guides/files.md).

## One livestream, many sources

RTMP frames carry a time. tgrtmp keeps that time growing for as long as the connection lasts, whatever you do:

- A [loop](../guides/looping.md) starts the file again, and the time of the livestream goes on.
- The next item of a [playlist](../guides/playlists.md) continues where the last one ended.
- During a [pause](../guides/player.md#pause) the last full picture is sent again, once a second.

The server sees one livestream that never ends, on one connection.

## Where the work runs

```text
your code ──► Player ──► worker thread ──► frames, one second ──► sender thread ──► Telegram
                         reads the file                           waits and sends
```

Every player has three threads: one reads, one sends, and one listens to the server. A [live window](../guides/live-window.md) adds one more. They wait most of the time, and the heavy part is C++ that does not hold Python's lock.

The [callbacks](../guides/reconnecting.md#know-when-it-happens) and `log` run on these threads. Keep them short, and use the tools of your framework to get back to your own thread, as in [the recipe for asyncio](../guides/recipes.md#use-it-with-asyncio).

## The first picture

A viewer can only start at a keyframe, a picture that is stored in full. After connecting, tgrtmp waits for the next one before it sends video, and holds the sound back for up to three seconds so that both start together. In a file from the start this is the first frame. When a live source comes back after a drop, it can take until the next keyframe.
