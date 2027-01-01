---
description: The RTMP connection, the clock and the container reader of tgrtmp, for programs that send their own frames.
---

# Low level

[Low level](../guides/low-level.md) in the guides shows how these work together.

## `connect()` { #connect }

Connect to an RTMP or RTMPS server and start publishing.

```python
connect(
    url,
    key,
    verify_tls=True,
    connect_timeout=15.0,
    command_timeout=10.0,
    send_timeout=15.0,
)
```

The arguments mean the same as those of [`publish()`](publish.md#publish).

**Returns** A [`Client`](#client).

**Raises**

- `RuntimeError`: The server can not be reached, or it refuses the stream.

## `Client` { #client }

A connection to the server. `connect()` makes one, and it goes to `Publisher.attach()`.

| Name | What it is |
| --- | --- |
| `is_closed` | Whether the connection is closed |
| `error` | Why it was closed, as text. Empty if there was no error. |
| `remote` | The IP address that was reached |
| `close()` | Stop publishing and close the connection |
| `wait_closed(timeout=0.0)` | Wait until it is closed. `False` when the time is over. |
| `send_metadata(amf_body)` | Send a finished `@setDataFrame` message |
| `send_audio(timestamp_ms, body)` | Send the body of one FLV audio tag |
| `send_video(timestamp_ms, body)` | Send the body of one FLV video tag |

The three `send_` methods send at once and as they are. A `Publisher` does that for you, in time.

## `Publisher` { #publisher }

Takes frames, waits until each one is due, and sends it.

```python
Publisher(lookahead_ms=1000, max_drift_ms=1000, wait_video_ms=1000, expect_video=False)
```

| Argument | What it is |
| --- | --- |
| `lookahead_ms` | How much is prepared before `feed_video()` and `feed_audio()` wait |
| `max_drift_ms` | How late a frame may be before the clock is set again |
| `wait_video_ms` | How long the sound waits for the first picture of a connection |
| `expect_video` | Whether the sound has to wait for a picture. A `Source` sets it when it finds a video track. |

| Name | What it is |
| --- | --- |
| `attach(client)` | Send to this connection. Its time starts again. |
| `detach()` | Let go of the connection. What still waits is lost. |
| `feed_video(dts_ms, pts_ms, annexb, keyframe, avcc_config)` | Take one H.264 picture |
| `feed_audio(pts_ms, asc, raw)` | Take one AAC frame without its header |
| `drain(timeout=10.0)` | Wait until everything is sent. `False` when the time is over. |
| `stop()` | End the sender thread for good |
| `on_discontinuity()` | Say that the times of the source jump now |
| `set_expect_video(expect)` | Change `expect_video` |
| `set_logger(logger)` | A function that gets the text of each warning. `None` takes it away. |

It has the same counters as the [`Player`](player.md#player): `connected`, `frames_sent`, `video_frames_sent`, `bytes_sent`, `frames_dropped`, `warnings`, `av_skew_ms`, `backlog_ms` and `send_blocked_ms`.

## `Source` { #source }

Takes the bytes of a TS, MP4, MOV or MKV file and gives the frames to a publisher.

```python
Source(publisher)
```

| Name | What it is |
| --- | --- |
| `feed(data)` | Take the next bytes, in pieces of any size |
| `finish()` | Say that the file is over |
| `prime(moov)` | Take the index of an MP4 that has it at the end |
| `feed_at(data, offset)` | Take bytes of an MP4 with their place in the file, after `prime()` |
| `saw_video` | Whether there is a video track |

`feed()` raises `RuntimeError` for a file that can not be published.
