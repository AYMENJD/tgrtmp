import time

import tgrtmp

URL = "rtmps://dc4-1.rtmp.t.me/s/"
KEY = "YOUR_STREAM_KEY"

# A clip of six seconds, again and again
player = tgrtmp.publish("clip.mp4", URL, KEY, loop=True)

while player.stats["loops"] < 3:
    time.sleep(0.1)

player.stop()
