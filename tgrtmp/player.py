import collections
import os
import threading
import time
import weakref


from ._core import Connector, Publisher, RefusedError, Relay, Source
from .client import (
    ZERO_MEDIA,
    _connected_message,
    _retry_message,
    _trailing_index,
    _versions_message,
)

__all__ = ["Player", "publish"]

CHUNK = 16384  # The size of one demuxer feed; also the pause latency bound.


class _Permanent(RuntimeError):
    pass


class _Playlist:
    """The ordered media a Player plays through. Internal: control it with
    the Player's own methods (play_next, next, add, remove, ...); every
    method is safe to call while the player runs, including from
    ``on_media_end``."""

    def __init__(self, items=None):
        self._lock = threading.Lock()
        self._items = []
        self._index = -1  # The playing item; -1 before the first one.

        for item in items or ():
            self.add(item)

    def add(self, source):
        """Appends ``source`` and returns its index."""
        with self._lock:
            self._items.append(source)

            return len(self._items) - 1

    def insert(self, index, source):
        """Inserts ``source`` before ``index``, with list semantics."""
        with self._lock:
            index = max(0, min(index, len(self._items)))
            self._items.insert(index, source)

            if index <= self._index:
                self._index += 1

    def insert_next(self, source):
        """Inserts ``source`` to play right after the current media, ahead
        of anything already queued."""
        with self._lock:
            self._items.insert(self._index + 1, source)

    def remove(self, index):
        """Removes the item at ``index``. The playing item cannot be
        removed."""
        with self._lock:
            if not 0 <= index < len(self._items):
                raise IndexError(f"no playlist item at index {index}")

            if index == self._index:
                raise ValueError("the playing item cannot be removed")

            del self._items[index]

            if index < self._index:
                self._index -= 1

    def remove_next(self):
        """Drops the item that would play next; True when one was dropped."""
        with self._lock:
            index = self._index + 1

            if index >= len(self._items):
                return False

            del self._items[index]

        return True

    def move(self, index, to):
        """Moves a pending item to another pending position."""
        with self._lock:
            if not 0 <= index < len(self._items) or not 0 <= to < len(self._items):
                raise IndexError("move needs indexes of existing items")

            if index == self._index or to == self._index:
                raise ValueError("the playing item cannot be moved")

            self._items.insert(to, self._items.pop(index))

    def clear(self):
        """Removes every pending item; the playing media finishes alone."""
        with self._lock:
            del self._items[self._index + 1 :]

    def __len__(self):
        """How many items the list holds, playing one included."""
        with self._lock:
            return len(self._items)

    def __getitem__(self, index):
        with self._lock:
            return self._items[index]

    @property
    def index(self):
        """The playing item's index; None before the first media starts."""
        with self._lock:
            return None if self._index < 0 else self._index

    @property
    def items(self):
        """A snapshot of the sources, playing one included."""
        with self._lock:
            return list(self._items)

    def _advance(self, repeat_all):
        # Worker only: the next source to play, or None at the end. With
        # repeat_all the list cycles back to its first item.
        with self._lock:
            index = self._index + 1

            if index >= len(self._items):
                if not (repeat_all and self._items):
                    return None

                index = 0

            self._index = index

            return self._items[index]

    def _has_next(self, repeat_all):
        with self._lock:
            index = self._index + 1

            if index < len(self._items):
                return True

            return bool(repeat_all and self._items)


def _stop_at_exit(ref):
    # A player someone forgot to stop() releases its connection when the
    # interpreter exits. The native handles are dropped here too: left to
    # interpreter teardown, they outlive their module and nanobind reports
    # them as leaks.
    player = ref()

    if player is None:
        return

    player.stop()

    player._src = None
    player._relay = None
    player._client = None
    player._connector = None
    player._pub = None
    player._thread = None


class _Window:
    """The rolling window of one live source: a thread of its own reads the
    source into it, so a pause holds its point while the live edge moves on.
    Past `cap` bytes the oldest ones go."""

    def __init__(self, source, cap, log):
        self._source = source
        self._cap = cap
        self._log = log

        self._chunks = collections.deque()  # What the player did not read yet.
        self._bytes = 0
        self._cond = threading.Condition()
        self._eof = False
        self._error = None
        self._closed = False
        self._fell_behind = False

        self._start()

    def _start(self):
        self._thread = threading.Thread(target=self._fill, daemon=True)
        self._thread.start()

    def __len__(self):
        with self._cond:
            return self._bytes

    def close(self):
        """Ends the thread, after the read it is in. The source stays open."""
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    def read(self):
        """Up to CHUNK bytes, waited for; empty at the end of the source."""
        with self._cond:
            if self._thread is None:
                self._start()  # The source failed before: try it again.

            while not self._chunks:
                if self._error is not None:
                    error, self._error = self._error, None
                    self._thread = None

                    raise error

                if self._eof or self._closed:
                    return b""

                self._cond.wait(0.5)

            fell_behind, self._fell_behind = self._fell_behind, False

            parts = []
            want = CHUNK

            while want > 0 and self._chunks:
                chunk = self._chunks[0]
                take = chunk[:want]

                parts.append(take)
                want -= len(take)

                if len(take) == len(chunk):
                    self._chunks.popleft()
                else:
                    self._chunks[0] = chunk[len(take) :]

                self._bytes -= len(take)

        if fell_behind:
            self._log(
                f"the pause outlived the rolling window "
                f"({self._cap} bytes); continuing from the "
                f"buffered past"
            )

        return b"".join(parts)

    def _fill(self):
        while not self._closed:
            chunk, error = b"", None

            try:
                chunk = _read(self._source, 65536)
            except Exception as failure:
                error = failure

            with self._cond:
                self._cond.notify_all()

                if error is not None:
                    self._error = error

                    return

                if not chunk:
                    self._eof = True

                    return

                self._chunks.append(chunk)
                self._bytes += len(chunk)

                while self._bytes > self._cap and len(self._chunks) > 1:
                    self._bytes -= len(self._chunks.popleft())
                    self._fell_behind = True


class Player:
    """A livestream that runs in the background, with the controls of a player.

    `publish` makes one. It starts at once in a thread of its own, and every method can
    be called from any thread, also from the callbacks.
    """

    def __init__(
        self,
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
        # A reconnect keeps the source handle, so the fresh demuxer rejoins a
        # live stream mid-GOP and the next keyframe follows within one GOP;
        # the hold must cover it, or the dimensionless onMetaData is sent
        # first and the server commits the livestream to audio-only (still
        # well under the 10s after which it drops a silent publisher).
        wait_video_ms=3000,
        freeze_interval=1.0,
        loop=False,
        window_bytes=0,
        playlist=None,
        on_connection=None,
        on_media_end=None,
        send_timeout=15.0,
        log=None,
    ):
        """Start publishing. Prefer `publish`, which also takes a path.

        Args:
            source (file): An open binary file, or anything with a `read(size)` method.
            url (str): The server URL, such as `rtmps://dc4-1.rtmp.t.me/s/`.
            key (str): The stream key.
            verify_tls (bool): Check the certificate of the server, and that it is for
                its name.
            connect_timeout (float): Seconds to wait for the connection.
            command_timeout (float): Seconds to wait for each answer while the stream is
                set up.
            reconnect_delay (float): Seconds before the first try after a drop. Each
                failed try doubles it.
            max_reconnect_delay (float): The longest wait between two tries, in seconds.
                A connection that lasted this long also sets the wait back to
                `reconnect_delay`.
            lookahead_ms (int): How far ahead of its time a frame is read and queued, in
                milliseconds.
            wait_video_ms (int): How long the sound waits for the first picture of a new
                connection, in milliseconds.
            freeze_interval (float): Seconds between two still pictures while the player
                is paused, or after the last frame.
            loop (bool | "all"): `True` repeats the file, `"all"` repeats the whole
                playlist.
            window_bytes (int): What `publish` calls `buffer_size`. It is for the live
                sources, also for those in the playlist. Files need none.
            playlist (iterable): What to play after the first source, on the same
                connection.
            on_connection (callable): Called as `on_connection(player, connected)` when
                the connection is up, and again when it is gone.
            on_media_end (callable): Called as `on_media_end(player)` when a source was
                read to its end, or had to be skipped. Not called between the rounds of
                `loop=True`.
            send_timeout (float): Seconds the server may accept no data before the
                connection counts as dropped.
            log (callable): Called with a line of text for each event and warning.
                `print` works.
        """
        if loop not in (True, False, "all"):
            raise ValueError("loop is True, False, or 'all'")

        if loop is True and playlist is not None:
            raise ValueError(
                "loop=True repeats the first source forever and the playlist "
                'would never play; use loop="all" to cycle the playlist'
            )

        self._source = source
        self._url = url
        self._key = key

        self._verify_tls = verify_tls
        self._connect_timeout = connect_timeout
        self._command_timeout = command_timeout
        self._send_timeout = send_timeout
        self._reconnect_delay = reconnect_delay
        self._max_reconnect_delay = max_reconnect_delay
        self._freeze_interval = max(0.05, float(freeze_interval))
        self._loop = loop
        self._playlist = (
            playlist if isinstance(playlist, _Playlist) else _Playlist(playlist)
        )

        self._loops = 0
        self._stall_seconds = 15.0  # Telegram drops a silent publisher at 10s.
        self._on_connection = on_connection
        self._on_media_end = on_media_end
        self._connected = False
        self.log = log or (lambda message: None)

        self._pub = Publisher(lookahead_ms=lookahead_ms, wait_video_ms=wait_video_ms)
        self._pub.set_logger(lambda message: self.log(f"warning: {message}"))
        self._lookahead_ms = float(lookahead_ms)

        # Joins the passes, the pauses and the media of the queue into one
        # stream timeline, and keeps the position within the source.
        self._relay = Relay(self._pub)
        self._client = None
        self._connector = Connector()  # Lets stop() end a connection attempt.
        self._managed_source = False  # publish() sets this for paths it opened.

        self._lock = threading.Lock()
        self._playing = True
        self._muted = False
        self._stopped = False
        self._eof = False
        self._hold_eof = False
        self._error = None
        self._refused = None

        # Whether a source gave frames so far, and how many could not be
        # published since the last one that did.
        self._good = False
        self._bad = 0
        self._bad_error = None

        # The rolling window of the source that plays, when it is a live one.
        self._window_cap = int(window_bytes)
        self._window = None
        self._open_window()

        # Rolling samples of (monotonic, bytes_sent) for the bitrate estimate.
        self._stat_lock = threading.Lock()
        self._samples = collections.deque()

        self._src = None

        # An MP4 with its index at the end: the demuxer is primed with it and
        # the media is fed by absolute offsets. None for everything else.
        self._feed_pos = None

        # Set to ask the worker to skip to the next playlist item.
        self._skip = False

        # The next chunk opens the source: its container shows there.
        self._opening = True

        # The first chunk read after a loop restart, verified before the
        # restart commits.
        self._pending = b""

        self._thread = threading.Thread(target=self._run, daemon=True)
        self.log(_versions_message())
        self._thread.start()

        weakref.finalize(self, _stop_at_exit, weakref.ref(self))

    @property
    def position(self):
        """Seconds into the current source.

        It stands still while the player is paused.
        """
        return self._relay.position_ms / 1000.0

    @property
    def paused(self):
        """Whether `pause()` holds the picture."""
        with self._lock:
            return not self._playing

    @property
    def muted(self):
        """Whether `mute()` holds back the sound."""
        with self._lock:
            return self._muted

    @property
    def stopped(self):
        """Whether the player is over, by `stop()` or by an error."""
        with self._lock:
            if self._stopped:
                return True

        return not self._thread.is_alive()

    @property
    def error(self):
        """What ended the player, as text, or `None`.

        A connection that is being retried is not an error.
        """
        return self._error

    @property
    def refused(self):
        """Why the server did not take the stream at the last try, as text, or `None`.

        A wrong stream key shows here. The player goes on trying, because a server can
        also refuse for a moment after a drop.
        """
        return self._refused

    @property
    def connected(self):
        """Whether the server is connected right now."""
        return self._connected

    @property
    def window_bytes(self):
        """Bytes waiting in the window of a live source. `None` without a window."""
        window = self._window

        return None if window is None else len(window)

    @property
    def publisher(self):
        """The `Publisher` below this player."""
        return self._pub

    @property
    def playlist(self):
        """The playlist, to look at. It has `items`, `index`, `len()` and `playlist[i]`.

        `index` is the item that plays now, and `None` while the first source does,
        which is not one of the items. Change the playlist with the methods of the
        player.
        """
        return self._playlist

    @property
    def loop(self):
        """What repeats: `True` for the file, `"all"` for the playlist, `False` for none.

        It can be changed at any time and counts from the next end of a source.
        """
        return self._loop

    @loop.setter
    def loop(self, value):
        if value not in (True, False, "all"):
            raise ValueError("loop is True, False, or 'all'")

        if value is True and self._playlist._has_next(False):
            raise ValueError(
                "the queue still has pending items; they would never play. "
                'Clear it first (player.clear()), or use loop="all"'
            )

        self._loop = value

    def pause(self):
        """Hold the picture.

        Viewers see a still image without sound, and the connection stays up.
        """
        with self._lock:
            self._playing = False

    def play(self):
        """Go on from where `pause()` stopped."""
        with self._lock:
            self._playing = True

    def mute(self):
        """Hold back the sound. The picture goes on."""
        with self._lock:
            self._muted = True
            self._relay.set_muted(True)

    def unmute(self):
        """Bring back the sound."""
        with self._lock:
            self._muted = False
            self._relay.set_muted(False)

    def play_next(self, source):
        """Put a source right after the current one, before everything that waits.

        Args:
            source (str | PathLike | file): A path, an open file or a live source, as
                for `publish`.

        Raises:
            RuntimeError: The player is over.
            ValueError: The player repeats one file with `loop=True`.
        """
        if self.stopped:
            raise RuntimeError("the player has ended; there is nothing left to feed")

        if self._loop is True:
            raise ValueError(
                "the player repeats one file (loop=True); queued items would never play"
            )

        self._playlist.insert_next(source)

    def add(self, source):
        """Put a source at the end of the playlist.

        Args:
            source (str | PathLike | file): A path, an open file or a live source, as
                for `publish`.

        Returns:
            The index of the new item.

        Raises:
            ValueError: The player repeats one file with `loop=True`.
        """
        if self._loop is True:
            raise ValueError(
                "the player repeats one file (loop=True); queued items would never play"
            )

        return self._playlist.add(source)

    def remove(self, index):
        """Take a waiting item out of the playlist.

        Args:
            index (int): Its place in `player.playlist.items`.

        Raises:
            IndexError: There is no such item.
            ValueError: The item is playing now.
        """
        self._playlist.remove(index)

    def remove_next(self):
        """Take out the item that would play next.

        Returns:
            Whether there was one.
        """
        return self._playlist.remove_next()

    def move(self, index, to):
        """Move a waiting item to another place in the playlist.

        Args:
            index (int): Where it is.
            to (int): Where it goes.
        """
        self._playlist.move(index, to)

    def clear(self):
        """Take out everything that waits. The current source plays to its end."""
        self._playlist.clear()

    def next(self):
        """Leave the current source and start the next one, on the same connection.

        Returns:
            `False` when nothing waits. The current source then goes on.

        Raises:
            RuntimeError: The player is over, and something still waits.
        """
        if not self.has_next():
            return False

        if self.stopped:
            raise RuntimeError("the player has ended")

        with self._lock:
            self._skip = True

        return True

    def has_next(self):
        """Whether `next()` has something to switch to."""
        return self._playlist._has_next(self._loop == "all")

    def stop(self):
        """End the livestream and close the connection.

        Calling it again does nothing.
        """
        with self._lock:
            if self._stopped:
                return

            self._stopped = True

        window = self._window

        if window is not None:
            window.close()

        # Nothing more will be sent: this releases a worker that waits for a
        # connection, for the pacer, or for a server that accepts no data.
        self._connector.cancel()
        self._pub.detach()

        # The callbacks run on the worker thread itself, so stop() may be
        # called from there (an on_media_end that stops the player): joining
        # the current thread raises, and the worker exits on its own the
        # moment it sees the flag. Everything after the join is safe from
        # either thread.
        if self._thread is not threading.current_thread():
            self._thread.join(timeout=30)

        self._pub.stop()

        if self._managed_source:
            try:
                self._source.close()
            except OSError:
                pass

    @property
    def frames_sent(self):
        """Audio and video frames sent so far.

        The few messages that describe the stream count too.
        """
        return self._pub.frames_sent

    @property
    def video_frames_sent(self):
        """Video frames sent so far."""
        return self._pub.video_frames_sent

    @property
    def bytes_sent(self):
        """Bytes of audio and video sent so far."""
        return self._pub.bytes_sent

    @property
    def frames_dropped(self):
        """Frames that were not sent. Those before the first keyframe count too."""
        return self._pub.frames_dropped

    @property
    def warnings(self):
        """How many warnings there were. Their text goes to `log`."""
        return self._pub.warnings

    @property
    def av_skew_ms(self):
        """How far sound and picture are apart on the stream, in milliseconds."""
        return self._pub.av_skew_ms

    @property
    def backlog_ms(self):
        """How late the oldest waiting frame is, in milliseconds.

        It is near zero on a healthy connection. When it grows, the upload is too slow
        for the video.
        """
        return self._pub.backlog_ms

    @property
    def send_blocked_ms(self):
        """Milliseconds spent sending in total. It grows fast on a slow connection."""
        return self._pub.send_blocked_ms

    @property
    def bitrate_kbps(self):
        """The upload of the last ten seconds or so, in kbit/s.

        It is measured between the times you read it.
        """
        now = time.monotonic()

        with self._stat_lock:
            samples = self._samples

            if not samples or now - samples[-1][0] >= 0.5:
                samples.append((now, self._pub.bytes_sent))

            while len(samples) > 2 and now - samples[0][0] > 10.0:
                samples.popleft()

            if len(samples) < 2:
                return 0.0

            (t0, b0), (t1, b1) = samples[0], samples[-1]

        dt = t1 - t0

        return (b1 - b0) * 8.0 / dt / 1000.0 if dt > 0 else 0.0

    @property
    def stats(self):
        """The state and all the numbers of the player, as one dictionary."""
        return {
            "position": self.position,
            "paused": self.paused,
            "muted": self.muted,
            "connected": self.connected,
            "stopped": self.stopped,
            "loops": self._loops,
            "bitrate_kbps": self.bitrate_kbps,
            "frames_sent": self.frames_sent,
            "video_frames_sent": self.video_frames_sent,
            "bytes_sent": self.bytes_sent,
            "frames_dropped": self.frames_dropped,
            "window_bytes": self.window_bytes,
            "av_skew_ms": self.av_skew_ms,
            "backlog_ms": self.backlog_ms,
            "send_blocked_ms": self.send_blocked_ms,
            "error": self.error,
            "refused": self.refused,
        }

    def _run(self):
        delay = self._reconnect_delay

        try:
            while not self._stopped:
                self._connected_at = None

                try:
                    self._session()

                    return

                except _Permanent as error:
                    self._error = str(error)
                    self.log(f"error: {error}")

                    return

                except (RuntimeError, ConnectionError, OSError) as error:
                    if self._stopped:
                        return

                    # Drops far apart are unrelated: only a server that keeps
                    # refusing earns the longer delays.
                    if (
                        self._connected_at is not None
                        and time.monotonic() - self._connected_at
                        >= self._max_reconnect_delay
                    ):
                        delay = self._reconnect_delay

                    refused = isinstance(error, RefusedError)
                    self._refused = str(error) if refused else None

                    self.log(_retry_message(error, delay))

                    if not self._sleep(delay):
                        return

                    delay = min(delay * 2, self._max_reconnect_delay)

                except Exception as error:  # Never die silently.
                    self._error = f"{type(error).__name__}: {error}"
                    self.log(f"error: {self._error}")

                    return

        finally:
            self._pub.detach()

            if self._client is not None:
                self._client.close()

            if self._window is not None:
                self._window.close()

    def _sleep(self, seconds):
        until = time.monotonic() + seconds

        while time.monotonic() < until:
            if self._stopped:
                return False

            time.sleep(max(0.0, min(0.1, until - time.monotonic())))

        return not self._stopped

    def _fire_connection(self, up):
        # Worker thread only; a user callback must never kill the session.
        callback = self._on_connection
        self._connected = up

        if callback is None:
            return

        try:
            callback(self, up)
        except Exception as error:
            self.log(f"error: the on_connection callback failed: {error}")

    def _fire_media_end(self):
        # Worker thread only; a user callback must never kill the session.
        callback = self._on_media_end

        if callback is None:
            return

        try:
            callback(self)
        except Exception as error:
            self.log(f"error: the on_media_end callback failed: {error}")

    def _session(self):
        url, key = self._url, self._key

        started = time.monotonic()

        client = self._connector.connect(
            url,
            key,
            verify_tls=self._verify_tls,
            connect_timeout=self._connect_timeout,
            command_timeout=self._command_timeout,
            send_timeout=self._send_timeout,
        )

        self._connected_at = time.monotonic()
        self._refused = None
        elapsed_ms = (self._connected_at - started) * 1000.0

        self._client = client
        self._pub.attach(client)

        self.log(_connected_message(url, client.remote, elapsed_ms))
        self._fire_connection(True)

        # The demuxer outlives the connection: a file goes on from where it
        # was, and a container that sends its headers once stays readable. A
        # live source went on alone, so its position measures from here.
        if not _seekable(self._source):
            self._relay.reset_position()

        if self._src is None:
            self._src = Source(self._relay)

        try:
            self._feed_loop(client)

        except RuntimeError as error:
            if client.is_closed:
                raise ConnectionError(str(error)) from error

            raise _Permanent(str(error)) from error

        finally:
            self._pub.detach()
            client.close()

            self._client = None
            self._fire_connection(False)

    def _feed_loop(self, client):
        # A live session that sends nothing while the source keeps
        # producing is a dead stream wearing an open connection: Telegram's
        # server drops a silent publisher after 10 seconds, so quiet past
        # the stall bound means the session is gone or doomed; reconnect.
        sent_mark = -1
        quiet_since = None

        # A connection that cannot drain the feed leaves frames past their
        # send time; saying so once a minute beats discovering it from the
        # viewers.
        backpressure_since = None
        backpressure_last_log = 0.0

        while not self._stopped:
            # Checked while paused too, and before the source is read: what is
            # fed to a dead connection is lost.
            if client.is_closed:
                raise ConnectionError("the server closed the connection")

            with self._lock:
                skip = self._skip
                self._skip = False

            if skip:
                self._switch()

                continue

            with self._lock:
                playing = self._playing

            if not playing or self._eof:
                if self._eof and not self._hold_eof:
                    self._hold_eof = True

                    self.log("The source ended; holding the last frame")

                if self._eof and self._switch():
                    continue

                if self._nothing_plays():
                    raise _Permanent(self._bad_error)

                if not self._relay.hold(int(self._freeze_interval * 1000)):
                    time.sleep(0.1)

                    continue

                self._sleep(self._freeze_interval)

                continue

            try:
                fed = self._feed_next()

            except OSError:
                raise

            except Exception as error:
                if self._stopped:
                    return

                if client.is_closed:
                    raise ConnectionError(str(error)) from error

                self._skip_bad(error)

                continue

            if not fed:
                continue

            sent = self._pub.frames_sent
            if sent != sent_mark:
                sent_mark = sent
                quiet_since = None
            elif quiet_since is None:
                quiet_since = time.monotonic()
            elif time.monotonic() - quiet_since >= self._stall_seconds:
                raise ConnectionError(
                    "the stream went silent while the source kept producing"
                )

            backlog = self._pub.backlog_ms
            now = time.monotonic()
            if backlog >= 500:
                if backpressure_since is None:
                    backpressure_since = now
                elif (
                    now - backpressure_since >= 10.0
                    and now - backpressure_last_log >= 60.0
                ):
                    backpressure_last_log = now
                    self.log(
                        f"warning: the connection is struggling to carry the stream "
                        f"({backlog:.0f}ms of media backed up); it may stall"
                    )
            else:
                backpressure_since = None

    def _feed_next(self):
        """Feeds the next chunk of the source; False when it was at its end."""
        chunk = self._next_chunk()

        if not chunk:
            self._src.finish()

            if not self._relay.saw_media:
                raise _Permanent(ZERO_MEDIA)

            self._good = True
            self._bad = 0

            if self._loop is True and self._restart():
                return False

            self._eof = True

            if self._stopped:
                return False

            self._fire_media_end()

            if not self._stopped:
                self._switch()

            return False

        if self._feed_pos is not None:
            self._src.feed_at(chunk, self._feed_pos)
            self._feed_pos += len(chunk)

        else:
            self._src.feed(chunk)

            if self._opening:
                self._opening = False
                self._prime(chunk)

        return True

    def _switch(self):
        """Moves on to the next media of the queue; False when none is left.
        An item that does not open costs a log line, not the stream."""
        for _ in range(len(self._playlist)):
            source = self._playlist._advance(self._loop == "all")

            if source is None:
                return False

            try:
                self._install(source)
            except (OSError, ValueError) as error:
                self._count_bad(error)

                if self._eof:
                    self._fire_media_end()

                if self._stopped:
                    return False
            else:
                return True

        return False

    def _count_bad(self, error):
        self._bad += 1
        self._bad_error = str(error) or type(error).__name__

        self.log(f"error: skipping a queued media: {self._bad_error}")

    def _nothing_plays(self):
        """True when no source gave a frame so far, and none is left to try."""
        return (
            self._bad > 0
            and not self._good
            and (self._bad > len(self._playlist) or not self.has_next())
        )

    def _skip_bad(self, error):
        """The source can not be published: the next one takes its place. Only
        a first source with nothing behind it ends the player."""
        if self._playlist.index is None and not self.has_next():
            raise error

        if self._relay.saw_media:
            self._good = True
            self._bad = 0

        self._count_bad(error)

        with self._lock:
            self._eof = True

        self._fire_media_end()

        if self._nothing_plays():
            raise _Permanent(self._bad_error)

        # A queue of nothing but bad media goes round at the pace of the stills.
        if self._bad > 1:
            self._relay.hold(int(self._freeze_interval * 1000))
            self._sleep(self._freeze_interval)

    def _install(self, source):
        """Swaps in a new source and starts its pass; the connection stays
        up and the stream timeline continues past the previous media. Paths
        are opened here and closed when the next media starts."""
        managed = isinstance(source, (str, os.PathLike))

        if managed:
            source = open(source, "rb")

        old, old_managed = self._source, self._managed_source
        self._source = source
        self._managed_source = managed

        self._open_window()
        self._begin_pass()

        if old_managed:
            try:
                old.close()
            except OSError:
                pass

        self.log("Switching to the next media")

    def _open_window(self):
        """Gives a live source its window, and ends the one before."""
        if self._window is not None:
            self._window.close()
            self._window = None

        if self._window_cap > 0 and not _seekable(self._source):
            self._window = _Window(self._source, self._window_cap, self._say)

    def _say(self, message):
        self.log(message)

    def _begin_pass(self):
        """Starts the source from its beginning, with a demuxer of its own;
        the relay continues the stream timeline."""
        self._relay.begin_pass()
        self._src = Source(self._relay)

        with self._lock:
            self._eof = False
            self._hold_eof = False

        self._feed_pos = None
        self._opening = True
        self._pending = b""

    def _prime(self, head):
        """An MP4 with its index at the end plays from that: the demuxer gets
        it now, and the media from the start by absolute offsets."""
        if self._window is not None:
            return

        index = _trailing_index(self._source, head)

        if index is None:
            return

        self._src.prime(index)
        self._source.seek(0)
        self._feed_pos = 0

        self.log("MP4 with a trailing index: recovered via a tail moov read")

    def _restart(self):
        try:
            self._source.seek(0)
        except (OSError, ValueError, AttributeError) as error:
            self.log(
                f"warning: the source cannot loop ({error}); holding the last frame"
            )

            return False

        # Verify the restart actually yields data before committing: a handle
        # whose seek is a no-op (or a live source whose reader already ended)
        # would otherwise restart forever and starve the stream.
        chunk = self._next_chunk()

        if not chunk:
            self.log("warning: the source cannot loop; holding the last frame")

            return False

        self._begin_pass()

        with self._lock:
            self._loops += 1

        self._pending = chunk

        self.log("Looping: the source restarted")

        return True

    def _next_chunk(self):
        if self._pending:
            chunk, self._pending = self._pending, b""

            return chunk

        if self._window is None:
            return _read(self._source, CHUNK)

        return self._window.read()


def _read(source, size):
    """Reads the source of a user. Whatever a network library raises is an
    OSError here, which is worth another try; a mistake in the code is not."""
    try:
        return source.read(size)
    except (OSError, ValueError, TypeError, AttributeError):
        raise
    except Exception as error:
        name = type(error).__name__

        raise OSError(f"the source failed: {name}: {error}") from error


def _seekable(source):
    check = getattr(source, "seekable", None)

    try:
        return bool(check()) if callable(check) else False
    except (OSError, ValueError):
        return False


def publish(source, url, key, *, buffer_size=0, log=None, **options) -> Player:
    """Publish a video to an RTMP(S) livestream.

    It returns at once, and the livestream runs in the background until `stop()` or the
    end of the program.

    Args:
        source (str | PathLike | file): A path, an open binary file, or a live source:
            anything with a `read(size)` method that returns bytes.
        url (str): The server URL, such as `rtmps://dc4-1.rtmp.t.me/s/`.
        key (str): The stream key.
        buffer_size (int): For live sources, how many bytes to keep for a pause. The one
            that plays is then read all the time. With `0` it is only read while the
            player plays.
        log (callable): Called with a line of text for each event and warning. `print`
            works.
        **options: The options of the player, listed below.

    Returns:
        The `Player` that controls the livestream.

    Raises:
        OSError: The file can not be opened.
        ValueError: The options do not fit together, such as `loop=True` with a
            playlist.
    """
    managed = isinstance(source, (str, os.PathLike))

    if managed:
        source = open(source, "rb")

    player = Player(source, url, key, window_bytes=int(buffer_size), log=log, **options)

    if managed:
        player._managed_source = True

    return player
