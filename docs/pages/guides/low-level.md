---
description: Use the RTMP connection, the clock and the container reader of tgrtmp on their own, or send your own H.264 frames to Telegram.
---

# Low level

`publish()` and `stream()` are made of three parts, and you can use them yourself:

- [`connect()`](../reference/low-level.md#connect) opens the connection and gives you a [`Client`](../reference/low-level.md#client).
- [`Publisher`](../reference/low-level.md#publisher) takes frames and sends each one when it is due.
- [`Source`](../reference/low-level.md#source) takes the bytes of a file and gives the frames to a publisher.

You need this for frames that you made yourself, or for a loop of your own. Nothing connects again by itself here.

## A file, by hand

```python
from tgrtmp import Publisher, Source, connect

publisher = Publisher()
publisher.set_logger(print)

client = connect(URL, KEY)
publisher.attach(client)

source = Source(publisher)
with open("movie.mp4", "rb") as file:
    while piece := file.read(65536):
        source.feed(piece)
source.finish()

publisher.drain(60)
publisher.detach()
client.close()
publisher.stop()
```

`feed()` waits when a second of frames is ready, so you can read as fast as you like.

An MP4 needs its index at the start here. For one with the [index at the end](#an-mp4-with-the-index-at-the-end), `feed()` raises an error that says so.

Call `drain()` before `detach()` or `close()`. It waits until the frames are sent, and what still waits when you detach is lost.

`connect()` raises `RuntimeError` when the server can not be reached or refuses the key. When the connection drops later, `client.is_closed` becomes `True` and `client.error` says why. `feed()` does not raise then, so look at the client between two pieces. A file that can not be published makes `feed()` or `finish()` raise `RuntimeError`.

## Your own frames

`feed_video()` takes one encoded H.264 picture with start codes, the form that encoders call Annex B. `feed_audio()` takes one AAC frame without its header. The native module has the helpers for both:

```python
from tgrtmp import Publisher, _core, connect

publisher = Publisher(expect_video=True)
publisher.attach(connect(URL, KEY))


def send_picture(ms, picture):
    keyframe = _core.is_keyframe(picture)
    config = _core.avcc_describe(picture)["record"] if keyframe else b""
    publisher.feed_video(ms, ms, picture, keyframe, config)


def send_sound(ms, frame):
    parts = _core.adts_parse(frame)
    publisher.feed_audio(ms, parts["asc"], parts["raw"])
```

- `ms` is the time of the frame in milliseconds, counted from any start. It decides when the frame is sent, so feed the frames in order and do not wait yourself.
- `feed_video()` wants that time twice: when the picture is decoded, and when it is shown. They differ only if your encoder makes B-frames.
- Start with a keyframe, and pass its configuration. Without one the picture can not start, and a warning says so.

Names that start with an underscore, such as `_core`, can change with a new version.

## An MP4 with the index at the end

`publish()` does this for you. By hand, read the index first and then feed the file by position:

```python
source = Source(publisher)
source.feed(start_of_file)  # Shows that it is an MP4
source.prime(index)  # The whole moov box
source.feed_at(piece, offset)  # Pieces with their place in the file
```

## After a drop

A publisher outlives its connections. Attach a new client and go on feeding:

```python
publisher.detach()
client = connect(URL, KEY)
publisher.attach(client)
```

It waits for the next keyframe and starts the time of the new connection near zero. The counters go on.

If your source jumps in time, call `publisher.on_discontinuity()`. A complete program is in [lowlevel_manual.py](https://github.com/AYMENJD/tgrtmp/blob/main/examples/lowlevel_manual.py).
