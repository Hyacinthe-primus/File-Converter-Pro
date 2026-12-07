"""Audio/video presets, run through a real ffmpeg when it is installed."""

import json
import shutil
import subprocess

import pytest

ffmpeg = shutil.which("ffmpeg")
ffprobe = shutil.which("ffprobe")
pytestmark = pytest.mark.skipif(
    ffmpeg is None or ffprobe is None,
    reason="ffmpeg/ffprobe not installed",
)


def _streams(path):
    out = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type",
            "-of",
            "csv=p=0",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout.split()


def _video_stream(path):
    out = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=profile,pix_fmt,width,height",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(out.stdout)["streams"][0]


def test_mp3_with_album_art_to_m4a(tmp_path):
    from converter.mixins import MediaConverters

    src = tmp_path / "song.mp3"
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=1",
            "-f",
            "lavfi",
            "-i",
            "color=red:s=64x64:d=1",
            "-map",
            "0:a",
            "-map",
            "1:v",
            "-frames:v",
            "1",
            "-codec:v",
            "mjpeg",
            "-disposition:v:0",
            "attached_pic",
            str(src),
        ],
        check=True,
    )
    dst = tmp_path / "song.m4a"

    assert MediaConverters()._ffmpeg_convert(str(src), str(dst), "audio_to_m4a")
    assert _streams(dst) == ["audio", "video"]


def test_10bit_hevc_video_to_mp4_is_8bit_h264(tmp_path):
    from converter.mixins import MediaConverters

    src = tmp_path / "phone.mov"
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=s=320x240:d=1",
            "-codec:v",
            "libx265",
            "-pix_fmt",
            "yuv420p10le",
            "-x265-params",
            "log-level=none",
            str(src),
        ],
        check=True,
    )
    dst = tmp_path / "phone.mp4"

    assert MediaConverters()._ffmpeg_convert(str(src), str(dst), "video_to_mp4")
    stream = _video_stream(dst)
    assert stream["profile"] == "High"
    assert stream["pix_fmt"] == "yuv420p"
    assert (stream["width"], stream["height"]) == (320, 240)


def test_odd_dimension_video_is_scaled_for_h264(tmp_path):
    from converter.mixins import MediaConverters

    src = tmp_path / "odd.mov"
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=s=321x241:d=1",
            "-codec:v",
            "libx265",
            "-pix_fmt",
            "yuv444p10le",
            "-x265-params",
            "log-level=none",
            str(src),
        ],
        check=True,
    )
    dst = tmp_path / "odd.mp4"

    assert MediaConverters()._ffmpeg_convert(str(src), str(dst), "video_to_mp4")
    stream = _video_stream(dst)
    assert stream["pix_fmt"] == "yuv420p"
    assert (stream["width"], stream["height"]) == (320, 240)
