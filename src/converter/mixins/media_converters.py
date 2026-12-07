"""Audio/video conversions via ffmpeg."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

_NO_WINDOW = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0


class MediaConverters:
    """Audio/video conversion methods for AdvancedConverterEngine."""

    @staticmethod
    def _find_ffmpeg() -> str | None:
        """Locate ffmpeg via the centralized resolver
        (PATH → app-local → common dirs → config file)."""
        from external_binaries import resolve_binary

        return resolve_binary("ffmpeg")

    def _ffmpeg_convert(self, src: str, dst: str, conversion_type: str) -> bool:
        ffmpeg = self._find_ffmpeg()
        if not ffmpeg:
            raise RuntimeError(
                "ffmpeg not found - install it with:\n"
                "  winget install -e --id Gyan.FFmpeg\n"
                "Paste the command above in Windows PowerShell."
            )

        ext = Path(dst).suffix.lower().lstrip(".")

        AUDIO_PRESETS = {
            "mp3": ["-codec:a", "libmp3lame", "-q:a", "2"],
            "wav": ["-codec:a", "pcm_s16le"],
            "aac": ["-codec:a", "aac", "-b:a", "192k"],
            "ogg": ["-codec:a", "libvorbis", "-q:a", "4"],
            "flac": ["-codec:a", "flac"],
            # Keep embedded album art as cover art; without this ffmpeg tries
            # to encode it as an H.264 video stream, which .m4a refuses.
            "m4a": ["-codec:a", "aac", "-b:a", "192k", "-codec:v", "copy", "-disposition:v:0", "attached_pic"],
        }

        h264_8bit = [
            # yuv420p keeps H.264 at 8-bit: from a 10-bit source (phone HEVC)
            # libx264 would otherwise write High 10, which most players can't open.
            "-codec:v",
            "libx264",
            "-crf",
            "23",
            "-pix_fmt",
            "yuv420p",
            # H.264 4:2:0 needs even dimensions; trim one pixel off odd inputs.
            "-vf",
            "scale=trunc(iw/2)*2:trunc(ih/2)*2",
            "-codec:a",
            "aac",
        ]
        VIDEO_PRESETS = {
            "mp4": h264_8bit,
            "webm": ["-codec:v", "libvpx-vp9", "-crf", "30", "-codec:a", "libopus"],
            "mkv": h264_8bit,
            "mov": h264_8bit,
            "avi": ["-codec:v", "libxvid", "-qscale:v", "4", "-codec:a", "libmp3lame"],
        }

        cmd = [ffmpeg, "-y", "-i", src]

        if ext in AUDIO_PRESETS:
            cmd.extend(AUDIO_PRESETS[ext])
        elif ext in VIDEO_PRESETS:
            cmd.extend(VIDEO_PRESETS[ext])
        else:
            cmd.extend(["-codec:v", "copy", "-codec:a", "copy"])

        cmd.append(dst)

        try:
            result = subprocess.run(cmd, capture_output=True, timeout=3600, creationflags=_NO_WINDOW)
            if result.returncode != 0:
                print(f"[ffmpeg] error: {result.stderr.decode(errors='replace')[-300:]}")
                return False
            return os.path.exists(dst)
        except Exception as e:
            print(f"[ffmpeg] {e}")
            return False
