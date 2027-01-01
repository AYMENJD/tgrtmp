"""Which tracks of a file are published, and what is said about the others: a
livestream has one H.264 picture and one AAC sound."""

import io
import subprocess

import pytest

import tgrtmp

from conftest import demux

VIDEO = "testsrc=size=160x120:rate=10:duration=2"
LOW, HIGH = "sine=frequency=440:duration=2", "sine=frequency=880:duration=2"


@pytest.fixture(scope="module")
def make(tmp_path_factory):
    directory = tmp_path_factory.mktemp("tracks")
    subtitles = directory / "subtitles.srt"
    subtitles.write_text("1\n00:00:00,100 --> 00:00:01,000\nhello\n")

    def build(name, *codecs, text=None, flags="+faststart", extra=()):
        path = directory / name
        sounds = (LOW, HIGH)[: len(codecs)]
        args = ["-f", "lavfi", "-i", VIDEO]
        for sound in sounds:
            args += ["-f", "lavfi", "-i", sound]
        if text:
            args += ["-i", str(subtitles)]
        for index in range(1 + len(sounds) + bool(text)):
            args += ["-map", str(index)]
        args += ["-c:v", "libx264", "-preset", "ultrafast", "-g", "10"]
        args += ["-pix_fmt", "yuv420p"]
        for index, codec in enumerate(codecs):
            args += [f"-c:a:{index}", codec]
        if text:
            args += ["-c:s", text]
        if path.suffix in (".mp4", ".mov"):
            args += ["-movflags", flags]
        subprocess.run(
            ["ffmpeg", "-y", *args, *extra, str(path)], check=True, capture_output=True
        )
        return str(path)

    return build


def track(path, index):
    """The AAC frames of one sound track, as ffmpeg reads them."""
    data = subprocess.run(
        ["ffmpeg", "-i", path, "-map", f"0:a:{index}", "-c", "copy", "-f", "adts", "-"],
        check=True,
        capture_output=True,
    ).stdout
    frames, at = [], 0
    while at < len(data):
        size = (data[at + 3] & 3) << 11 | data[at + 4] << 3 | data[at + 5] >> 5
        frames.append(data[at + 7 : at + size])
        at += size
    return frames


def sound(collector):
    return [frame["data"] for frame in collector.frames if not frame["video"]]


@pytest.mark.parametrize(
    "name, codec",
    [
        ("opus.mp4", "libopus"),
        ("ac3.mp4", "ac3"),
        ("mp3.mp4", "libmp3lame"),
        ("pcm.mov", "pcm_s16le"),
        ("opus.ts", "libopus"),
        ("ac3.ts", "ac3"),
        ("eac3.ts", "eac3"),
        ("opus.mkv", "libopus"),
    ],
)
def test_a_sound_that_is_not_aac_is_noticed(make, name, codec):
    path = make(name, codec)
    collector = demux(path, chunk_size=4096)
    assert collector.has_video
    assert sound(collector) == []
    assert len(collector.warnings) == 1, collector.warnings
    assert "not AAC" in collector.warnings[0]
    assert tgrtmp.needs_transcode(path) is True


def test_an_mpeg2_picture_is_noticed(make):
    path = make("mpeg2.ts", "aac", extra=["-c:v", "mpeg2video", "-r", "25"])
    collector = demux(path)
    assert len(collector.warnings) == 1, collector.warnings
    assert "not H.264" in collector.warnings[0]
    assert tgrtmp.needs_transcode(path) is True


# QuickTime stores a high sample rate in a layout of its own.
@pytest.mark.parametrize("rate", ["44100", "96000"])
def test_a_quicktime_file_keeps_its_sound(make, rate):
    path = make(f"aac{rate}.mov", "aac", extra=["-ar", rate])
    collector = demux(path)
    assert sound(collector) == track(path, 0) != []
    assert collector.warnings == []
    assert tgrtmp.needs_transcode(path) is False


@pytest.mark.parametrize(
    "name, flags",
    [
        ("two.mp4", "+faststart"),
        ("fragmented.mp4", "+frag_keyframe+empty_moov"),
        ("two.mkv", None),
        ("two.ts", None),
    ],
)
def test_only_the_first_of_two_languages_plays(make, name, flags):
    path = make(name, "aac", "aac", flags=flags)
    first, second = track(path, 0), track(path, 1)
    assert first != second
    collector = demux(path)
    assert sound(collector) == first
    assert collector.warnings == []
    assert tgrtmp.needs_transcode(path) is False


@pytest.mark.parametrize("suffix", ["mp4", "mkv", "ts"])
def test_the_aac_track_is_found_behind_another_codec(make, suffix):
    path = make(f"behind.{suffix}", "ac3", "aac")
    collector = demux(path)
    assert sound(collector) == track(path, 1) != []
    assert collector.warnings == []
    assert tgrtmp.needs_transcode(path) is False


@pytest.mark.parametrize("name, text", [("text.mkv", "srt"), ("text.mp4", "mov_text")])
def test_subtitles_are_no_reason_to_warn(make, name, text):
    path = make(name, "aac", text=text)
    collector = demux(path)
    assert sound(collector) == track(path, 0)
    assert collector.warnings == []
    assert tgrtmp.needs_transcode(path) is False


def test_a_file_without_sound_is_fine(make):
    path = make("silent.mp4")
    assert demux(path).warnings == []
    with open(path, "rb") as handle:
        assert tgrtmp.needs_transcode(io.BytesIO(handle.read())) is False
