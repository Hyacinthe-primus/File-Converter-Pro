"""Audio/video presets, run through a real ffmpeg when it is installed."""

import shutil
import subprocess

import pytest

ffmpeg = shutil.which("ffmpeg")
pytestmark = pytest.mark.skipif(ffmpeg is None, reason="ffmpeg not installed")


def _streams(path):
    out = subprocess.run(
        [shutil.which("ffprobe"), "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path)],
        capture_output=True,
        text=True,
        check=True,
    )
    return out.stdout.split()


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
