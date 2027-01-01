import os
import time
from urllib.parse import urlsplit

from ._core import CollectorSink, Publisher, RefusedError, connect, openssl_version
from ._core import Source as _Source
from ._version import __version__

# A source that ends without producing one frame is broken, and no control
# path should spin or sit silently on it.
ZERO_MEDIA = (
    "The source produced no media. If this is an MP4, remux it with its "
    "index in front first: ffmpeg -i input -c copy -movflags +faststart output.mp4"
)

# The largest moov box a recovery is willing to read.
_MOOV_CAP = 128 * 1024 * 1024


def _tail_moov(handle):
    """Walk the top-level MP4 box headers with seeks; return (moov_bytes,
    moov_offset) when the index comes after the media, else None. A non-MP4
    or a non-seekable handle returns None. Moves the handle."""
    media_seen = False

    try:
        handle.seek(0)

        if handle.read(16)[4:8] != b"ftyp":
            return None

        handle.seek(0, 2)
        size = handle.tell()

        pos = 0

        while pos + 8 <= size:
            handle.seek(pos)
            header = handle.read(16)

            if len(header) < 8:
                return None

            box_size = int.from_bytes(header[0:4], "big")
            box_type = header[4:8]
            header_len = 8

            if box_size == 1:
                if len(header) < 16:
                    return None

                box_size = int.from_bytes(header[8:16], "big")
                header_len = 16

            elif box_size == 0:
                box_size = size - pos

            if box_size < header_len or pos + box_size > size:
                return None

            if box_type == b"mdat":
                media_seen = True

            elif box_type == b"moov":
                if not media_seen or box_size > _MOOV_CAP:
                    return None

                handle.seek(pos)
                moov = handle.read(box_size)

                if len(moov) != box_size:
                    return None

                return moov, pos

            pos += box_size

    except (OSError, ValueError, AttributeError):
        return None

    return None


def _trailing_index(handle, head):
    """The index of an MP4 that carries it at the end, looked up when `head`,
    its first chunk, was just read; else None, with the handle back where it
    was. Playing such a file to its end first would keep the stream silent
    for as long as reading it takes."""
    if head[4:8] != b"ftyp":
        return None

    try:
        at = handle.tell()
        found = _tail_moov(handle)
        handle.seek(at)
    except (OSError, ValueError, AttributeError):
        return None

    return found and found[0]


# How much of a source the probe reads before concluding: container headers
# and the first frames live in the first megabytes of any supported file.
_PROBE_BYTES = 8 * 1024 * 1024

# Media between the video track appearing and the audio verdict: interleaved
# audio follows the first keyframe within kilobytes.
_PROBE_AUDIO_BYTES = 512 * 1024


def needs_transcode(source) -> bool:
    """Whether a file has to be converted before it can be published.

    It reads up to 8 MB from the start of the file, and the index of an MP4. `True`
    means that the container is not supported, that no H.264 video was found, or that
    the file has sound but none of it is AAC.

    Args:
        source (str | PathLike | file): A path, or an open binary file that can seek.

    Returns:
        `False` when the video can be published as it is.

    Raises:
        OSError: The file can not be opened.
        ValueError: The source can not seek, as a live source.
    """
    if isinstance(source, (str, os.PathLike)):
        handle, managed = open(source, "rb"), True
    else:
        handle, managed = source, False

    try:
        handle.seek(0)
    except (OSError, ValueError, AttributeError):
        if managed:
            handle.close()

        raise ValueError(
            "needs_transcode reads a file; pass a path or a seekable file"
        ) from None

    try:
        head = handle.read(8)
        collector = CollectorSink()
        src = _Source(collector)

        if len(head) < 8:
            return True  # Not enough bytes to be any supported container.

        tail = None

        if head[4:8] == b"ftyp":
            tail = _tail_moov(handle)  # Seeks around; None for a front moov.

        handle.seek(0)
        chunks = iter(_read_chunks(handle))

        # The first feed sniffs the container; priming needs that verdict,
        # so it only comes after (the player recovers the same way).
        try:
            src.feed(next(chunks, b""))
        except RuntimeError:
            return True

        if collector.warnings:
            return True

        offset = 0 if tail is not None else None

        if offset is not None:
            try:
                src.prime(tail[0])
            except RuntimeError:
                return True  # A moov the demuxers refuse is a transcode case.

            handle.seek(0)

        fed = 0

        for chunk in chunks:
            try:
                if offset is None:
                    src.feed(chunk)

                else:
                    src.feed_at(chunk, offset)
                    offset += len(chunk)

            except RuntimeError:
                return True  # The demuxers refuse what publishing would refuse.

            fed += len(chunk)

            if collector.warnings:
                return True  # Codec complaints: the same ones publishing logs.

            if collector.has_video and fed >= _PROBE_AUDIO_BYTES:
                break

            # The frames were only needed for the verdict: dropping them
            # keeps the probe's memory at one chunk instead of the sample.
            collector.clear()

            if fed >= _PROBE_BYTES:
                break

        return bool(collector.warnings) or not collector.has_video
    finally:
        if managed:
            handle.close()
        else:
            try:
                handle.seek(0)
            except (OSError, ValueError, AttributeError):
                pass


def _connected_message(url, remote, elapsed_ms):
    """The one-line connection notice: the host, its numeric address when
    the two differ, and how long reaching it took."""
    host = urlsplit(url).hostname or url
    address = f" ({remote})" if remote and remote != host else ""

    return f"Connected to {host}{address} in {elapsed_ms:.0f}ms"


def _retry_message(error, delay):
    """What a failed or lost connection says in the log."""
    if isinstance(error, RefusedError):
        return (
            f"{error}. Is the stream key right, and is nothing else using it? "
            f"Retrying in {delay:.0f} seconds..."
        )

    return f"The RTMP connection dropped ({error}); retrying in {delay:.0f} seconds..."


def _versions_message():
    return f"tgrtmp {__version__} ({openssl_version()})"


class SourceError(RuntimeError):
    """The source can not be published.

    Its container or its codecs are not supported, or it is damaged.

    Only `stream` raises it. A `Player` stops and has the text in `error`.
    """


def _read_chunks(source, size=65536):
    # A file-like object, an iterable of bytes, or a zero-argument callable
    # returning bytes until it returns b"" or None.
    read = getattr(source, "read", None)

    if read is not None:
        while True:
            chunk = read(size)

            if not chunk:
                return

            yield chunk

        return

    try:
        iterator = iter(source)
    except TypeError:
        while True:
            chunk = source()

            if not chunk:
                return

            yield chunk

        return

    yield from iterator


def _feed(src, source):
    """Feeds a whole source, pausing after every chunk: what drives this
    decides whether to go on, and continues where it stopped."""
    chunks = _read_chunks(source)
    head = next(chunks, b"")
    index = _trailing_index(source, head)

    if head:
        src.feed(head)

        yield

    if index is not None:
        # The index first, then the media against its absolute offsets.
        src.prime(index)
        source.seek(0)
        offset = 0

        for chunk in _read_chunks(source):
            src.feed_at(chunk, offset)
            offset += len(chunk)

            yield

    else:
        for chunk in chunks:
            src.feed(chunk)

            yield

    src.finish()


def stream(
    source,
    url,
    key,
    *,
    verify_tls=True,
    connect_timeout=15.0,
    command_timeout=10.0,
    reconnect_delay=1.0,
    max_reconnect_delay=30.0,
    lookahead_ms=1000,
    send_timeout=15.0,
    stop=None,
    log=None,
):
    """Publish one source and wait until it ends.

    It reconnects after a drop like `publish`, but has no controls.

    Args:
        source (str | PathLike | file | iterable | callable): A path, an open file, a
            live source, an iterable of bytes, or a function that returns bytes until it
            returns `b""`.
        url (str): The server URL, such as `rtmps://dc4-1.rtmp.t.me/s/`.
        key (str): The stream key.
        verify_tls (bool): Check the certificate of the server, and that it is for its
            name.
        connect_timeout (float): Seconds to wait for the connection.
        command_timeout (float): Seconds to wait for each answer while the stream is set
            up.
        reconnect_delay (float): Seconds before the first try after a drop. Each failed
            try doubles it.
        max_reconnect_delay (float): The longest wait between two tries, in seconds. A
            connection that lasted this long also sets the wait back to
            `reconnect_delay`.
        lookahead_ms (int): How far ahead of its time a frame is read and queued, in
            milliseconds.
        send_timeout (float): Seconds the server may accept no data before the
            connection counts as dropped.
        stop (callable): Called again and again while it publishes. When it returns
            `True`, the livestream ends.
        log (callable): Called with a line of text for each event and warning. `print`
            works.

    Returns:
        The `Publisher`, for its counters.

    Raises:
        OSError: The file can not be opened.
        SourceError: The source can not be published.
    """
    publisher = Publisher(lookahead_ms=lookahead_ms)

    # A path is opened here and closed when the publish ends.
    opened = None

    if isinstance(source, (str, os.PathLike)):
        opened = open(source, "rb")
        source = opened

    if log is not None:
        # Warnings about what the server will not accept are surfaced through
        # the same log: nothing fails silently.
        publisher.set_logger(lambda message: log(f"warning: {message}"))

    delay = reconnect_delay
    log = log or (lambda message: None)

    log(_versions_message())

    # One demuxer for the whole source: a drop costs the connection, not the
    # place in a file, nor the headers of a container sent only once.
    feed = _feed(_Source(publisher), source)

    try:
        while stop is None or not stop():
            client = None

            try:
                started = time.monotonic()

                client = connect(
                    url,
                    key,
                    verify_tls=verify_tls,
                    connect_timeout=connect_timeout,
                    command_timeout=command_timeout,
                    send_timeout=send_timeout,
                )

                connected = time.monotonic()
                elapsed_ms = (connected - started) * 1000.0

                publisher.attach(client)

                log(_connected_message(url, client.remote, elapsed_ms))

                while True:
                    if stop is not None and stop():
                        return publisher

                    if client.is_closed:
                        raise ConnectionError("the server closed the connection")

                    # A broken source is permanent: its errors propagate
                    # instead of triggering a reconnect.
                    try:
                        next(feed)
                    except StopIteration:
                        break
                    except RuntimeError as error:
                        raise SourceError(str(error)) from error

                # EOF without a single frame is a broken source: say so
                # instead of returning a silent zero-frame publish.
                if publisher.frames_sent == 0:
                    raise SourceError(ZERO_MEDIA)

                # A finite source: let the pacer flush everything it holds.
                publisher.drain(10.0)
                client.wait_closed(1.0)

                if stop is None or not stop():
                    log("The source ended")

                return publisher

            except SourceError:
                raise

            except (RuntimeError, ConnectionError, OSError) as error:
                # Drops far apart are unrelated: only a server that keeps
                # refusing earns the longer delays.
                if (
                    client is not None
                    and time.monotonic() - connected >= max_reconnect_delay
                ):
                    delay = reconnect_delay

                if stop is not None and stop():
                    return publisher

                log(_retry_message(error, delay))

                if stop is None:
                    time.sleep(delay)
                else:
                    for _ in range(int(delay * 10)):
                        if stop():
                            return publisher

                        time.sleep(0.1)

                delay = min(delay * 2, max_reconnect_delay)

            finally:
                publisher.detach()

                if client is not None:
                    client.close()

    finally:
        publisher.stop()

        if opened is not None:
            opened.close()

    return publisher
