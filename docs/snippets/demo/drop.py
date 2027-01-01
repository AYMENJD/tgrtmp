import time

import tgrtmp

URL = "rtmps://dc4-1.rtmp.t.me/s/"
KEY = "YOUR_STREAM_KEY"

player = tgrtmp.publish("movie.mp4", URL, KEY, log=print)

# The connection is cut after six seconds.
# There is nothing to write for that.
time.sleep(15)

player.stop()
