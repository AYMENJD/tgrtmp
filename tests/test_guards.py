"""Guards: nothing the Telegram server will not accept may pass silently;
it fails loudly, or warns-and-degrades visibly."""

import contextlib
import time

import pytest

import tgrtmp._core as core

from rtmp_test_server import RtmpTestServer
from test_publisher import ASC, URL, interframe, keyframe, wait_for  # noqa: F401

# An ASC with an explicit sampling frequency (index 15): unparseable for the
# stream, rejected with a clear message by the reference too.
BAD_ASC = bytes([0b0001_0111, 0b1000_0000])


@contextlib.contextmanager
def session():
    """A server, a client and an attached publisher."""
    server = RtmpTestServer()
    server.__enter__()
    client = core.connect(URL.format(server.port), "key")
    publisher = core.Publisher()
    publisher.attach(client)
    try:
        yield server, client, publisher
    finally:
        publisher.stop()
        client.close()
        server.__exit__()


def test_unsupported_audio_dropped_with_warning():
    with session() as (server, client, publisher):
        seen = []
        publisher.set_logger(seen.append)
        publisher.feed_audio(0, BAD_ASC, b"A0")
        publisher.feed_audio(21, BAD_ASC, b"A1")
        publisher.feed_video(0, 0, keyframe(), True, b"AVCC")
        time.sleep(0.2)
        # The unsupported audio never reached the stream; the video flows; and
        # exactly one warning fired (not one per frame).
        assert all(m[0] != 8 for m in server.media)
        assert wait_for(lambda: any(m[0] == 9 for m in server.media))
        drops = [message for message in seen if "Dropping audio" in message]
        assert len(drops) == 1, seen
        assert publisher.warnings >= 1
        # Good audio still flows afterwards.
        publisher.feed_audio(64, ASC, b"A2")
        assert wait_for(lambda: any(m[0] == 8 for m in server.media))


def test_logger_callback_may_touch_the_publisher():
    # The warning fires from inside a locked feed path; the callback must be
    # able to call back into the publisher without deadlocking.
    with session() as (server, client, publisher):
        publisher.set_logger(
            lambda message: (publisher.connected, publisher.frames_sent)
        )
        publisher.feed_video(0, 0, keyframe(), True, b"")  # No config -> warning.
        time.sleep(0.2)
        assert publisher.warnings >= 1


def test_keyframe_without_config_warns():
    with session() as (server, client, publisher):
        seen = []
        publisher.set_logger(seen.append)
        publisher.feed_video(0, 0, keyframe(), True, b"")  # Keyframe, no config.
        time.sleep(0.2)
        assert server.media == []  # Gated.
        assert any("SPS/PPS" in message for message in seen), seen


def sized_keyframe(width, height):
    """A keyframe whose parameter sets declare this size."""

    def ue(value):
        return bin(value + 1)[2:].rjust(2 * (value + 1).bit_length() - 1, "0")

    columns, rows = -(-width // 16), -(-height // 16)
    crop = (
        ue(0) + ue((columns * 16 - width) // 2) + ue(0) + ue((rows * 16 - height) // 2)
    )
    bits = (
        ue(0) * 2
        + ue(2)
        + ue(1)
        + "0"
        + ue(columns - 1)
        + ue(rows - 1)
        + "11"
        + "1"
        + crop
    )
    bits += "01"  # No VUI, then the stop bit.
    bits = bits.ljust(-(-len(bits) // 8) * 8, "0")
    sps = bytes([0x67, 66, 0, 30]) + int(bits, 2).to_bytes(len(bits) // 8, "big")
    return b"".join(
        b"\0\0\0\1" + unit for unit in (sps, b"\x68\xce\x3c\x80", b"\x65\x88")
    )


def aspect_warnings(*sizes, reconnect=False):
    with session() as (server, client, publisher):
        seen = []
        publisher.set_logger(seen.append)
        for index, size in enumerate(sizes):
            if reconnect and index:
                publisher.attach(client)  # Starts over, as after a drop.
            frame = sized_keyframe(*size)
            config = core.avcc_describe(frame)
            assert (config["width"], config["height"]) == size
            publisher.feed_video(index * 33, index * 33, frame, True, config["record"])
        return [message for message in seen if "16:9" in message]


@pytest.mark.parametrize(
    "size, verdict",
    [
        ((640, 480), "640x480 video will look 33% too wide"),
        ((720, 1280), "720x1280 video will look 216% too wide"),
        ((1920, 800), "1920x800 video will look 35% too tall"),
    ],
)
def test_a_video_that_will_be_stretched_warns_once(size, verdict):
    (warning,) = aspect_warnings(size, size)  # Once, not per keyframe.
    assert verdict in warning and "pad=1280:720" in warning


@pytest.mark.parametrize(
    "size", [(1280, 720), (1920, 1080), (854, 480), (852, 480), (848, 480), (426, 240)]
)
def test_a_video_that_is_nearly_16_9_does_not_warn(size):
    """854x480 is as close as an even width gets: nobody sees 0.1%."""
    assert aspect_warnings(size) == []


def test_the_stretch_warning_is_not_repeated_after_a_reconnect():
    size = (640, 480)
    assert len(aspect_warnings(size, size, size, reconnect=True)) == 1
    assert len(aspect_warnings(size, (1920, 800), reconnect=True)) == 2


def test_audio_hold_expiry_warns():
    with RtmpTestServer() as server:
        client = core.connect(URL.format(server.port), "key")
        publisher = core.Publisher(wait_video_ms=100)
        publisher.set_expect_video(True)  # Video expected...
        publisher.attach(client)
        seen = []
        publisher.set_logger(seen.append)
        try:
            # ...but no keyframe with a config ever arrives: inter frames only.
            for index in range(8):
                publisher.feed_video(index * 33, index * 33, interframe(), False, b"")
                publisher.feed_audio(index * 21, ASC, b"A%d" % index)
                time.sleep(0.03)
            assert any("audio-only" in message for message in seen), seen
            # The stream still published (audio-only), visibly.
            assert any(m[0] == 8 for m in server.media)
        finally:
            publisher.stop()
            client.close()
