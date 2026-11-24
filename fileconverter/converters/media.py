"""Audio and video conversion with FFmpeg (a static build ships with the app via imageio-ffmpeg)."""

from __future__ import annotations

import glob
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from ..core.errors import ConversionCancelled, ConversionError
from ..core.registry import Converter, JobContext
from ._util import CREATE_NO_WINDOW

log = logging.getLogger("fileconverter")

AUDIO_IN = ["mp3", "wav", "ogg", "flac", "aac", "m4a", "m4r", "wma", "opus", "aiff", "amr", "ac3", "ape", "mka"]
AUDIO_OUT = ["mp3", "wav", "ogg", "flac", "aac", "m4a", "m4r", "wma", "opus", "aiff", "amr", "ac3"]
VIDEO_IN = ["mp4", "mkv", "avi", "mov", "webm", "wmv", "flv", "m4v", "mpeg", "3gp", "ts", "ogv", "vob"]
VIDEO_OUT = ["mp4", "mkv", "avi", "mov", "webm", "wmv", "flv", "m4v", "mpeg", "3gp", "ts", "ogv"]

# muxer, codec arguments, honours bitrate, max bitrate (kbps)
AUDIO_SPECS: dict[str, tuple[str, list[str], bool, int]] = {
    "mp3": ("mp3", ["-c:a", "libmp3lame"], True, 320),
    "wav": ("wav", ["-c:a", "pcm_s16le"], False, 0),
    "ogg": ("ogg", ["-c:a", "libvorbis"], True, 500),
    "flac": ("flac", ["-c:a", "flac"], False, 0),
    "aac": ("adts", ["-c:a", "aac"], True, 512),
    "m4a": ("ipod", ["-c:a", "aac"], True, 512),
    "m4r": ("ipod", ["-c:a", "aac"], True, 512),
    "wma": ("asf", ["-c:a", "wmav2"], True, 192),
    "opus": ("opus", ["-c:a", "libopus"], True, 510),
    "aiff": ("aiff", ["-c:a", "pcm_s16be"], False, 0),
    "amr": ("amr", ["-c:a", "libopencore_amrnb", "-ar", "8000", "-ac", "1", "-b:a", "12.2k"], False, 0),
    "ac3": ("ac3", ["-c:a", "ac3"], True, 640),
}
# Codec already in the source that can be copied without re-encoding for each audio target.
AUDIO_COPY = {"mp3": {"mp3"}, "aac": {"aac"}, "m4a": {"aac", "alac"}, "flac": {"flac"}, "ogg": {"vorbis"}, "opus": {"opus"}, "ac3": {"ac3"}, "wma": {"wmav2"}}
OPUS_RATES = {48000, 24000, 16000, 12000, 8000}

VIDEO_SPECS: dict[str, dict] = {
    "mp4": {"f": "mp4", "v": "libx264", "a": "aac", "extra": ["-movflags", "+faststart"]},
    "m4v": {"f": "mp4", "v": "libx264", "a": "aac", "extra": ["-movflags", "+faststart"]},
    "mov": {"f": "mov", "v": "libx264", "a": "aac", "extra": ["-movflags", "+faststart"]},
    "mkv": {"f": "matroska", "v": "libx264", "a": "aac", "extra": []},
    "avi": {"f": "avi", "v": "mpeg4", "a": "libmp3lame", "extra": ["-vtag", "xvid"]},
    "webm": {"f": "webm", "v": "libvpx-vp9", "a": "libopus", "extra": []},
    "wmv": {"f": "asf", "v": "wmv2", "a": "wmav2", "extra": []},
    "flv": {"f": "flv", "v": "libx264", "a": "aac", "extra": []},
    "mpeg": {"f": "mpeg", "v": "mpeg2video", "a": "mp2", "extra": []},
    "3gp": {"f": "3gp", "v": "libx264", "a": "aac", "extra": ["-profile:v", "baseline", "-level", "3.0"]},
    "ts": {"f": "mpegts", "v": "libx264", "a": "aac", "extra": []},
    "ogv": {"f": "ogg", "v": "libtheora", "a": "libvorbis", "extra": []},
}
VIDEO_COPY = {
    "mp4": ({"h264", "hevc", "mpeg4", "av1"}, {"aac", "mp3", "alac", "ac3"}),
    "m4v": ({"h264", "hevc", "mpeg4"}, {"aac", "mp3", "alac", "ac3"}),
    "mov": ({"h264", "hevc", "mpeg4", "prores", "mjpeg"}, {"aac", "mp3", "alac", "pcm_s16le", "pcm_s24le"}),
    "mkv": ({"h264", "hevc", "vp8", "vp9", "av1", "mpeg4", "mpeg2video", "theora", "mjpeg"},
            {"aac", "mp3", "opus", "vorbis", "flac", "ac3", "eac3", "dts", "pcm_s16le", "alac", "mp2", "truehd"}),
    "webm": ({"vp8", "vp9", "av1"}, {"opus", "vorbis"}),
    "ts": ({"h264", "hevc", "mpeg2video"}, {"aac", "mp3", "ac3", "mp2", "eac3"}),
}
CRF = {
    "libx264": {"high": 18, "medium": 23, "low": 28},
    "libvpx-vp9": {"high": 24, "medium": 32, "low": 40},
}
QSCALE = {"high": 2, "medium": 4, "low": 7}
THEORA_Q = {"high": 9, "medium": 7, "low": 5}
MPEG_RATES = [23.976, 24.0, 25.0, 29.97, 30.0, 50.0, 59.94, 60.0]


# ---------------------------------------------------------------------------
# ffmpeg binary
# ---------------------------------------------------------------------------
_ffmpeg_path: list[str | None] = []


def ffmpeg_exe() -> str | None:
    if _ffmpeg_path:
        return _ffmpeg_path[0]
    found = None
    env = os.environ.get("FCT_FFMPEG")
    if env and os.path.isfile(env):
        found = env
    if found is None and getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        matches = glob.glob(os.path.join(base, "imageio_ffmpeg", "binaries", "ffmpeg*.exe"))
        if matches:
            found = matches[0]
    if found is None:
        try:
            import imageio_ffmpeg

            found = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            found = shutil.which("ffmpeg")
    _ffmpeg_path.append(found)
    return found


# ---------------------------------------------------------------------------
# probing
# ---------------------------------------------------------------------------
@dataclass
class MediaInfo:
    duration: float | None = None
    video: list[dict] = field(default_factory=list)
    audio: list[dict] = field(default_factory=list)

    @property
    def main_video(self) -> dict | None:
        for v in self.video:
            if not v.get("attached_pic"):
                return v
        return None


_STREAM_RE = re.compile(r"Stream #\d+:\d+(?:\[[^\]]*\])?(?:\([^)]*\))?: (Video|Audio): (\w+)(.*)")


def probe(path: Path) -> MediaInfo:
    exe = ffmpeg_exe()
    if not exe:
        raise ConversionError("FFmpeg is missing, so audio/video conversion is unavailable.", fatal=True)
    proc = subprocess.run(
        [exe, "-hide_banner", "-nostdin", "-i", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        creationflags=CREATE_NO_WINDOW, stdin=subprocess.DEVNULL, timeout=60,
    )
    text = proc.stderr
    info = MediaInfo()
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if m:
        h, mi, s = m.groups()
        info.duration = int(h) * 3600 + int(mi) * 60 + float(s)
    for line in text.splitlines():
        sm = _STREAM_RE.search(line)
        if not sm:
            continue
        kind, codec, rest = sm.groups()
        if kind == "Video":
            entry = {"codec": codec, "attached_pic": "(attached pic)" in rest}
            size = re.search(r"(\d{2,5})x(\d{2,5})", rest)
            if size:
                entry["width"], entry["height"] = int(size.group(1)), int(size.group(2))
            fps = re.search(r"([\d.]+) fps", rest) or re.search(r"([\d.]+) tbr", rest)
            if fps:
                try:
                    entry["fps"] = float(fps.group(1))
                except ValueError:
                    pass
            info.video.append(entry)
        else:
            entry = {"codec": codec}
            rate = re.search(r"(\d+) Hz", rest)
            if rate:
                entry["sample_rate"] = int(rate.group(1))
            info.audio.append(entry)
    if not info.video and not info.audio:
        raise ConversionError("This file is not a valid audio/video file, or it is damaged.", fatal=True)
    return info


# ---------------------------------------------------------------------------
# running
# ---------------------------------------------------------------------------
_NOISE = ("Conversion failed!", "Error while", "Nothing was written", "Exiting normally")


def _summarise(lines: list[str]) -> str:
    useful = [l.strip() for l in lines if l.strip() and not l.strip().startswith(_NOISE)]
    if not useful:
        useful = [l.strip() for l in lines if l.strip()]
    text = " ".join(useful[-3:])
    if "Invalid data found" in text:
        return "The file is not a valid audio/video file, or it is damaged."
    if "No space left" in text:
        return "Not enough disk space."
    return text[:400] or "unknown error"


def run_ffmpeg(cmd: list[str], ctx: JobContext, duration: float | None, label: str) -> None:
    log.debug("ffmpeg: %s", subprocess.list2cmdline(cmd))
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
        creationflags=CREATE_NO_WINDOW,
    )
    errors: deque[str] = deque(maxlen=60)
    state = {"t": 0.0, "end": False}

    def read_stdout():
        assert proc.stdout is not None
        for raw in proc.stdout:
            line = raw.decode("utf-8", "replace").strip()
            if line.startswith(("out_time_us=", "out_time_ms=")):
                try:
                    state["t"] = max(state["t"], int(line.split("=", 1)[1]) / 1_000_000)
                except ValueError:
                    pass
            elif line == "progress=end":
                state["end"] = True

    def read_stderr():
        assert proc.stderr is not None
        for raw in proc.stderr:
            errors.append(raw.decode("utf-8", "replace").rstrip())

    threads = [threading.Thread(target=read_stdout, daemon=True), threading.Thread(target=read_stderr, daemon=True)]
    for t in threads:
        t.start()
    try:
        while proc.poll() is None:
            if ctx.cancelled:
                proc.kill()
                proc.wait(10)
                raise ConversionCancelled()
            if duration and duration > 0:
                ctx.progress(min(0.99, state["t"] / duration), f"{label} {_fmt_time(state['t'])} / {_fmt_time(duration)}")
            else:
                ctx.progress(None, f"{label} {_fmt_time(state['t'])}")
            time.sleep(0.25)
    finally:
        if proc.poll() is None:
            proc.kill()
        for t in threads:
            t.join(5)
    if proc.returncode != 0:
        raise ConversionError(f"FFmpeg could not convert the file: {_summarise(list(errors))}")


def _fmt_time(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


# ---------------------------------------------------------------------------
# command building
# ---------------------------------------------------------------------------
def _base(src: Path) -> list[str]:
    exe = ffmpeg_exe()
    if not exe:
        raise ConversionError("FFmpeg is missing, so audio/video conversion is unavailable.", fatal=True)
    return [exe, "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-progress", "pipe:1", "-nostats", "-i", str(src)]


def audio_cmd(src: Path, dst: Path, dst_fmt: str, info: MediaInfo, ctx: JobContext, copy: bool) -> list[str]:
    o = ctx.options
    muxer, codec_args, uses_bitrate, max_kbps = AUDIO_SPECS[dst_fmt]
    cmd = _base(src) + ["-vn", "-sn", "-dn", "-map", "0:a:0", "-map_metadata", "0"]
    if copy:
        cmd += ["-c:a", "copy"]
    else:
        cmd += codec_args
        src_rate = info.audio[0].get("sample_rate") if info.audio else None
        if dst_fmt == "ogg":
            # Vorbis works best in quality (VBR) mode; fixed bitrates fail for low sample rates.
            cmd += ["-q:a", str(_vorbis_quality(o.audio_bitrate))]
        elif uses_bitrate:
            cmd += ["-b:a", f"{min(o.audio_bitrate, max_kbps)}k"]
        if dst_fmt != "amr":
            if o.audio_sample_rate and (dst_fmt != "opus" or o.audio_sample_rate in OPUS_RATES):
                cmd += ["-ar", str(o.audio_sample_rate)]
            elif src_rate and src_rate < 16000 and dst_fmt in ("ogg", "mp3", "aac", "m4a", "m4r", "wma"):
                cmd += ["-ar", "22050"]  # e.g. 8 kHz voice recordings
            if o.audio_channels:
                cmd += ["-ac", str(o.audio_channels)]
    if dst_fmt == "m4r" and (info.duration or 0) > 40:
        cmd += ["-t", "40"]
        ctx.warn("iPhone ringtones are limited to 40 seconds, so the audio was trimmed.")
    cmd += ["-f", muxer, str(dst)]
    return cmd


def _vorbis_quality(kbps: int) -> int:
    for limit, q in ((64, 0), (96, 2), (128, 4), (160, 5), (192, 6), (256, 8), (320, 9)):
        if kbps <= limit:
            return q
    return 10


def _scale_filter(o) -> str:
    if o.video_resolution:
        return f"scale=-2:'2*trunc(min({o.video_resolution},ih)/2)',setsar=1"
    return "scale='2*trunc(iw/2)':'2*trunc(ih/2)',setsar=1"


def video_cmd(src: Path, dst: Path, src_fmt: str, dst_fmt: str, info: MediaInfo, ctx: JobContext, copy: bool) -> list[str]:
    o = ctx.options
    spec = VIDEO_SPECS[dst_fmt]
    cmd = _base(src) + ["-map", "0:v:0"]
    if not o.video_remove_audio:
        cmd += ["-map", "0:a?" if copy else "0:a:0?"]
    cmd += ["-sn", "-dn", "-map_metadata", "0"]
    if copy:
        cmd += ["-c", "copy"]
        main = info.main_video or {}
        if main.get("codec") == "hevc" and dst_fmt in ("mp4", "m4v", "mov"):
            cmd += ["-tag:v", "hvc1"]
        if o.video_remove_audio:
            cmd += ["-an"]
        if dst_fmt in ("mp4", "m4v", "mov"):
            cmd += ["-movflags", "+faststart"]
        cmd += ["-f", spec["f"], str(dst)]
        return cmd

    q = o.video_quality
    vcodec = spec["v"]
    cmd += ["-vf", _scale_filter(o), "-c:v", vcodec, "-pix_fmt", "yuv420p"]
    if vcodec == "libx264":
        cmd += ["-crf", str(CRF["libx264"][q]), "-preset", "fast"]
    elif vcodec == "libvpx-vp9":
        cmd += ["-crf", str(CRF["libvpx-vp9"][q]), "-b:v", "0", "-row-mt", "1", "-deadline", "good", "-cpu-used", "4"]
    elif vcodec in ("mpeg4", "mpeg2video", "wmv2"):
        cmd += ["-q:v", str(QSCALE[q])]
    elif vcodec == "libtheora":
        cmd += ["-q:v", str(THEORA_Q[q])]
    fps = o.video_fps
    src_fps = (info.main_video or {}).get("fps")
    if dst_fmt == "mpeg":
        target = fps or src_fps or 25.0
        fps = min(MPEG_RATES, key=lambda r: abs(r - target))
        cmd += ["-r", f"{fps:g}"]
    elif fps:
        cmd += ["-r", str(fps)]
    elif src_fmt == "gif" or (src_fps and src_fps > 120):
        cmd += ["-r", "25" if not src_fps or src_fps > 120 else f"{src_fps:g}"]
    if o.video_remove_audio or not info.audio:
        cmd += ["-an"]
    else:
        acodec = spec["a"]
        kbps = min(o.audio_bitrate, 192 if acodec in ("wmav2",) else 320)
        cmd += ["-c:a", acodec, "-b:a", f"{kbps}k"]
        if acodec == "mp2":
            cmd += ["-ar", "48000"]
        elif acodec == "libopus":
            cmd += ["-ar", "48000"]
        elif o.audio_sample_rate:
            cmd += ["-ar", str(o.audio_sample_rate)]
        if o.audio_channels:
            cmd += ["-ac", str(o.audio_channels)]
    cmd += spec["extra"] + ["-f", spec["f"], str(dst)]
    return cmd


def gif_cmd(src: Path, dst: Path, ctx: JobContext) -> list[str]:
    o = ctx.options
    vf = (
        f"fps={o.gif_fps},scale='min({o.gif_width},iw)':-1:flags=lanczos,"
        "split[s0][s1];[s0]palettegen=stats_mode=diff[p];[s1][p]paletteuse=dither=bayer:bayer_scale=3"
    )
    return _base(src) + ["-map", "0:v:0", "-an", "-sn", "-dn", "-vf", vf, "-loop", "0", "-f", "gif", str(dst)]


def _can_copy_video(info: MediaInfo, src_fmt: str, dst_fmt: str, ctx: JobContext) -> bool:
    o = ctx.options
    if not o.video_smart_copy or o.video_resolution or o.video_fps or src_fmt == "gif":
        return False
    allowed = VIDEO_COPY.get(dst_fmt)
    main = info.main_video
    if not allowed or not main:
        return False
    if any(v.get("attached_pic") for v in info.video) or len(info.video) > 1:
        return False
    if main["codec"] not in allowed[0]:
        return False
    if not o.video_remove_audio and any(a["codec"] not in allowed[1] for a in info.audio):
        return False
    return True


def _can_copy_audio(info: MediaInfo, src_fmt: str, dst_fmt: str, ctx: JobContext) -> bool:
    o = ctx.options
    if not o.video_smart_copy or o.audio_sample_rate or o.audio_channels or not info.audio:
        return False
    if dst_fmt not in AUDIO_COPY or info.audio[0]["codec"] not in AUDIO_COPY[dst_fmt]:
        return False
    # Re-encoding is what people expect for audio->audio (e.g. to change bitrate);
    # copying is used when extracting the soundtrack from a video, or when only the container changes.
    return src_fmt in VIDEO_IN or src_fmt in ("m4a", "mka", "aac", "m4r")


class MediaConverter(Converter):
    name = "FFmpeg"

    def is_available(self) -> bool:
        return ffmpeg_exe() is not None

    def edges(self):
        edges = []
        for s in AUDIO_IN:
            for d in AUDIO_OUT:
                if s != d:
                    edges.append((s, d, 1.0))
        for s in VIDEO_IN:
            for d in VIDEO_OUT + AUDIO_OUT + ["gif"]:
                if s != d:
                    edges.append((s, d, 1.0))
        for d in VIDEO_OUT:
            edges.append(("gif", d, 1.5))
        return edges

    def convert(self, src, dst, src_fmt, dst_fmt, ctx):
        ctx.progress(0.0, "Reading media information")
        info = probe(src)
        if dst_fmt == "gif":
            if not info.main_video:
                raise ConversionError("This file has no video track.", fatal=True)
            run_ffmpeg(gif_cmd(src, dst, ctx), ctx, info.duration, "Creating GIF")
            return [dst]
        if dst_fmt in AUDIO_SPECS:
            if not info.audio:
                raise ConversionError("This file has no audio track.", fatal=True)
            if _can_copy_audio(info, src_fmt, dst_fmt, ctx):
                try:
                    run_ffmpeg(audio_cmd(src, dst, dst_fmt, info, ctx, copy=True), ctx, info.duration, "Extracting audio")
                    return [dst]
                except ConversionCancelled:
                    raise
                except ConversionError:
                    log.info("audio stream copy failed, re-encoding", exc_info=True)
            run_ffmpeg(audio_cmd(src, dst, dst_fmt, info, ctx, copy=False), ctx, info.duration, "Converting audio")
            return [dst]
        if not info.main_video:
            raise ConversionError("This file has no video track.", fatal=True)
        if _can_copy_video(info, src_fmt, dst_fmt, ctx):
            try:
                run_ffmpeg(video_cmd(src, dst, src_fmt, dst_fmt, info, ctx, copy=True), ctx, info.duration, "Remuxing (no quality loss)")
                return [dst]
            except ConversionCancelled:
                raise
            except ConversionError:
                log.info("stream copy failed, re-encoding", exc_info=True)
        run_ffmpeg(video_cmd(src, dst, src_fmt, dst_fmt, info, ctx, copy=False), ctx, info.duration, "Encoding video")
        return [dst]
