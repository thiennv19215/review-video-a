"""Unit and FFmpeg integration tests for video cutting and TikTok policy scanning."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from core.tiktok_policy import scan_text_for_policy
from core.video_processor import build_contact_sheet, extract_frames, inspect_video


class TestPipeline(unittest.TestCase):
    def test_tiktok_policy_scanner_catches_violations(self) -> None:
        bad_text = "Sản phẩm này cam kết 100% chữa khỏi dứt điểm, nhắn Zalo 0912345678 để mua."
        hits = scan_text_for_policy(bad_text)
        categories = {h.category for h in hits}
        self.assertTrue(len(hits) >= 3)
        self.assertIn("Cam kết tuyệt đối / Phóng đại", categories)
        self.assertIn("Điều hướng ra ngoài nền tảng", categories)

    def test_tiktok_policy_scanner_allows_safe_copy(self) -> None:
        safe_text = "Bình giữ nhiệt dung tích 500ml, thiết kế gọn nhẹ, bấm vào giỏ hàng góc trái màn hình nhé."
        hits = scan_text_for_policy(safe_text)
        self.assertEqual(hits, [])

    def test_ffmpeg_inspect_extract_and_contact_sheet(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            video_path = tmp_dir / "sample_9_16.mp4"

            cmd = [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "color=c=navy:s=720x1280:d=3",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=44100:cl=mono",
                "-shortest",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                str(video_path),
            ]
            subprocess.run(cmd, capture_output=True, text=True, check=True)

            meta = inspect_video(video_path)
            self.assertEqual(meta.width, 720)
            self.assertEqual(meta.height, 1280)
            self.assertTrue(meta.is_tiktok_9_16)
            self.assertTrue(meta.has_audio)
            self.assertEqual(meta.tech_warnings, [])

            frames = extract_frames(video_path, tmp_dir / "frames", meta.duration_sec, max_frames=4)
            self.assertEqual(len(frames), 4)
            for f in frames:
                self.assertTrue(f.path.exists())

            sheet = build_contact_sheet(frames, tmp_dir / "sheet.jpg", cols=2)
            self.assertIsNotNone(sheet)
            assert sheet is not None
            self.assertTrue(sheet.exists())


if __name__ == "__main__":
    unittest.main()
