"""FFprobe inspection and FFmpeg frame-cutting utilities."""

from __future__ import annotations

import json
import math
import subprocess
from dataclasses import dataclass
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


@dataclass
class VideoMetadata:
    path: Path
    width: int
    height: int
    duration_sec: float
    fps: float
    has_audio: bool
    file_size_mb: float
    aspect_ratio: str
    is_tiktok_9_16: bool
    tech_warnings: list[str]


@dataclass
class ExtractedFrame:
    index: int
    timestamp_sec: float
    timestamp_label: str
    path: Path


def format_timestamp(seconds: float) -> str:
    """Format seconds into MM:SS.s string."""
    mins = int(seconds // 60)
    secs = seconds % 60
    return f"{mins:02d}:{secs:04.1f}"


def _parse_fps(rate_str: str) -> float:
    if not rate_str or "/" not in rate_str:
        return 0.0
    num, den = rate_str.split("/", 1)
    try:
        d = float(den)
        return round(float(num) / d, 2) if d != 0 else 0.0
    except ValueError:
        return 0.0


def inspect_video(video_path: Path) -> VideoMetadata:
    """Inspect video technical metadata using ffprobe."""
    if not video_path.exists():
        raise FileNotFoundError(f"Video not found: {video_path}")

    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    probe = json.loads(result.stdout)

    streams = probe.get("streams", [])
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video_stream:
        raise ValueError(f"No video stream found in {video_path}")

    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    width = int(video_stream.get("width", 0))
    height = int(video_stream.get("height", 0))
    fps = _parse_fps(video_stream.get("r_frame_rate", "0/1"))

    duration_str = probe.get("format", {}).get("duration") or video_stream.get("duration") or "0"
    duration_sec = round(float(duration_str), 2)
    file_size_mb = round(video_path.stat().st_size / (1024 * 1024), 2)

    ratio = (width / height) if height else 0.0
    is_9_16 = abs(ratio - (9 / 16)) <= 0.03
    aspect_label = f"{width}:{height}"
    if is_9_16:
        aspect_label = f"9:16 ({width}x{height})"

    warnings: list[str] = []
    if not is_9_16:
        warnings.append(f"Tỷ lệ khung hình không chuẩn 9:16 ({width}x{height}). TikTok ưu tiên 9:16.")
    if width < 720 or height < 1280:
        warnings.append(f"Độ phân giải thấp ({width}x{height}), nên tối thiểu 720x1280 (khuyên 1080x1920).")
    if duration_sec < 3.0:
        warnings.append(f"Video quá ngắn ({duration_sec}s).")
    if not audio_stream:
        warnings.append("Video không có track âm thanh (thiếu thoại/nhạc nền).")

    return VideoMetadata(
        path=video_path,
        width=width,
        height=height,
        duration_sec=duration_sec,
        fps=fps,
        has_audio=audio_stream is not None,
        file_size_mb=file_size_mb,
        aspect_ratio=aspect_label,
        is_tiktok_9_16=is_9_16,
        tech_warnings=warnings,
    )


def extract_frame_at(video_path: Path, timestamp_sec: float, output_path: Path) -> Path:
    """Extract a single JPEG frame at the given timestamp."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{max(0.0, timestamp_sec):.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(output_path),
    ]
    subprocess.run(cmd, capture_output=True, text=True, check=True)
    return output_path


def extract_frames(
    video_path: Path,
    output_dir: Path,
    duration_sec: float,
    max_frames: int = 8,
) -> list[ExtractedFrame]:
    """Evenly extract key frames from the video for visual inspection."""
    output_dir.mkdir(parents=True, exist_ok=True)
    count = max(1, max_frames)
    if duration_sec <= 0.5:
        timestamps = [0.0]
    elif count == 1:
        timestamps = [duration_sec / 2.0]
    else:
        start = min(0.25, duration_sec * 0.05)
        end = max(start, duration_sec - min(0.25, duration_sec * 0.05))
        step = (end - start) / (count - 1)
        timestamps = [round(start + i * step, 2) for i in range(count)]

    frames: list[ExtractedFrame] = []
    for idx, ts in enumerate(timestamps, start=1):
        frame_path = output_dir / f"frame_{idx:02d}_{ts:.2f}s.jpg"
        extract_frame_at(video_path, ts, frame_path)
        if frame_path.exists():
            frames.append(
                ExtractedFrame(
                    index=idx,
                    timestamp_sec=ts,
                    timestamp_label=format_timestamp(ts),
                    path=frame_path,
                )
            )
    return frames


def build_contact_sheet(
    frames: list[ExtractedFrame],
    output_path: Path,
    cols: int = 4,
    thumb_width: int = 360,
) -> Path | None:
    """Combine extracted frames into a labeled contact sheet grid."""
    if not frames:
        return None

    opened: list[tuple[ExtractedFrame, Image.Image]] = []
    for f in frames:
        img = Image.open(f.path).convert("RGB")
        ratio = img.height / img.width if img.width else 1.0
        thumb_h = max(1, int(thumb_width * ratio))
        img = img.resize((thumb_width, thumb_h), Image.Resampling.LANCZOS)
        opened.append((f, img))

    cell_w = thumb_width
    cell_h = max(img.height for _, img in opened)
    rows = math.ceil(len(opened) / cols)
    padding = 12
    sheet_w = cols * cell_w + (cols + 1) * padding
    sheet_h = rows * cell_h + (rows + 1) * padding

    sheet = Image.new("RGB", (sheet_w, sheet_h), (18, 18, 22))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()

    for idx, (frame, img) in enumerate(opened):
        r = idx // cols
        c = idx % cols
        x = padding + c * (cell_w + padding)
        y = padding + r * (cell_h + padding)
        sheet.paste(img, (x, y))

        badge = f"#{frame.index} {frame.timestamp_label}"
        draw.rectangle([x + 6, y + 6, x + 118, y + 26], fill=(0, 0, 0))
        draw.text((x + 12, y + 10), badge, fill=(255, 220, 90), font=font)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, format="JPEG", quality=90)
    return output_path
