import time

import tgrtmp

URL = "rtmps://dc4-1.rtmp.t.me/s/"
KEY = "YOUR_STREAM_KEY"

player = tgrtmp.publish("movie.mp4", URL, KEY)
time.sleep(5)

player.pause()  # Viewers see a still picture
time.sleep(4)

player.play()  # It goes on from the same place
time.sleep(4)

player.mute()  # The picture goes on without sound
time.sleep(3)

player.unmute()
time.sleep(3)

player.stop()
