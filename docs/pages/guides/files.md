---
description: Which video files can go to a Telegram livestream as they are, how to check one, and the FFmpeg command for the rest.
---

# Files

tgrtmp does not change your video. So the file has to contain what Telegram's server takes: H.264 pictures and AAC sound.

{{ files_table }}

Everything else has to be converted once. It is a good idea to do that before the livestream, because encoding needs much more processor time than publishing.

## Ask before you publish

```python
import tgrtmp

if tgrtmp.needs_transcode("clip.mkv"):
    print("Convert it first")
```

It looks at the start of the file, up to 8 MB. `False` means that the video can be published. A file with sound that is not AAC gives `True`, and one without any sound gives `False`.

To see what is inside, use `ffprobe`. It comes with FFmpeg and prints the codecs:

```bash
ffprobe -v error -show_entries stream=codec_name -of csv=p=0 clip.mkv
```

```text
h264
aac
```

## Convert a file

If only the container is wrong, such as AVI or FLV with H.264 and AAC, nothing is encoded and it takes seconds:

```bash
ffmpeg -i input.avi -c copy output.mp4
```

If only the sound is wrong, the video is copied:

```bash
ffmpeg -i input.mkv -c:v copy -c:a aac output.mp4
```

If the video is wrong, it has to be encoded again:

```bash
ffmpeg -i input.webm -c:v libx264 -pix_fmt yuv420p -c:a aac output.mp4
```

The [home page](../index.md) has a picker that gives you the command for your file.

## A good file for a livestream

This makes a 720p file with a steady bitrate and a full picture every two seconds:

```bash
ffmpeg -i input.mp4 \
  -vf "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2" \
  -r 30 -g 60 \
  -c:v libx264 -preset medium -b:v 2500k -maxrate 2500k -bufsize 5000k -pix_fmt yuv420p \
  -c:a aac -b:a 128k -ar 44100 \
  output.mp4
```

- **`-b:v 2500k`**: Your upload has to carry this all the time, plus the sound. Choose less for a slow connection.
- **`-g 60`**: At 30 pictures per second, every two seconds one is stored in full. After a [lost connection](reconnecting.md) a live source starts again at such a picture.
- **`-vf`**: Black bars instead of a stretched picture, see below.

## The shape of the picture

Telegram stretches livestreams to 16:9. When your video has another shape, tgrtmp publishes it and warns you once:

```text
warning: The 720x1280 video will look 216% too wide: Telegram stretches livestreams to 16:9. To keep its shape, add black bars with this ffmpeg filter: -vf "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2"
```

The filter in the warning keeps the shape and adds black bars. Adding them means encoding the video again.

## More than one language

A livestream has one sound. From a file with several, the first AAC track is published. To take another one, here the second, choose it with FFmpeg:

```bash
ffmpeg -i input.mkv -map 0:v:0 -map 0:a:1 -c copy output.mkv
```

Subtitles are left out.

## MP4 files with the index at the end

Many programs write the index of an MP4 or MOV at the end of the file. Such a file starts at once too, because tgrtmp reads the index from there first. This works when the file can seek, so with a path or an open file.

From a pipe or a download the index comes too late. Move it to the front:

```bash
ffmpeg -i input.mp4 -c copy -movflags +faststart output.mp4
```

## Files in memory

An object with `read()` and `seek()` works like a file on the disk:

```python
import io

tgrtmp.publish(io.BytesIO(data), URL, KEY)
```

You open it, so you close it, after `player.stop()`. Files that you gave as a path are closed for you.
