import time

import tgrtmp

URL = "rtmps://dc4-1.rtmp.t.me/s/"
KEY = "YOUR_STREAM_KEY"

player = tgrtmp.publish(
    "intro.mp4", URL, KEY, playlist=["movie.mp4"]
)
time.sleep(4)

player.next()  # The movie, on the same connection
time.sleep(5)

player.play_next("news.mp4")
player.next()
time.sleep(5)

player.stop()
