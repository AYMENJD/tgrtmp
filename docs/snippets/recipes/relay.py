import threading
import time

import streamlink
import tgrtmp

SOURCE = "https://example.org/live"
URL = "rtmps://dc4-1.rtmp.t.me/s/"
KEY = "YOUR_STREAM_KEY"


class Live:
    """A source that ends when it fails."""

    def __init__(self):
        while True:
            try:
                self.file = streamlink.streams(SOURCE)["best"].open()
                return
            except (streamlink.StreamlinkError, KeyError, OSError) as error:
                print("The source is not there:", error)
                time.sleep(10)

    def read(self, size):
        try:
            return self.file.read(size)
        except OSError as error:
            print("The source failed:", error)
            return b""


while True:
    ended = threading.Event()
    source = Live()
    player = tgrtmp.publish(
        source, URL, KEY, on_media_end=lambda player: ended.set(), log=print
    )

    while not player.stopped:
        if ended.wait(1):
            ended.clear()
            last, source = source, Live()  # The last picture stays until then
            player.add(source)
            last.file.close()

    print("The player ended:", player.error)
    source.file.close()
    time.sleep(10)
