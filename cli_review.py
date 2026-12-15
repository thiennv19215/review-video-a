"""CLI script to cut frames, check product size & TikTok policy for a local video."""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from config import Settings
from core.catalog import lookup
from core.report_formatter import format_report_text, run_review_pipeline


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Kiểm tra video AI: cắt frame, so sánh kích cỡ sản phẩm gốc & bắt lỗi chính sách TikTok."
    )
    parser.add_argument("--video", required=True, help="Đường dẫn tới file video AI (.mp4, .mov...)")
    parser.add_argument("--ref", action="append", default=[], help="Ảnh sản phẩm gốc (có thể truyền nhiều --ref)")
    parser.add_argument("--name", default="", help="Tên sản phẩm")
    parser.add_argument("--size", default="", help="Kích cỡ chuẩn của sản phẩm (vd: cao 20cm, dung tích 500ml)")
    parser.add_argument("--notes", default="", help="Kịch bản / prompt đầu vào để đối chiếu")
    parser.add_argument("--sku", help="Mã sản phẩm trong sku.json")
    args = parser.parse_args()

    settings = Settings.load()
    video_path = Path(args.video).resolve()
    ref_paths = [Path(p).resolve() for p in args.ref]
    if args.sku:
        if args.size or args.name or ref_paths:
            parser.error("Dùng --sku riêng với --video và --notes.")
        try:
            args.name, args.size, ref_paths = lookup(args.sku)
        except ValueError as exc:
            parser.error(str(exc))

    job_id = datetime.now().strftime("cli_%Y%m%d_%H%M%S")
    job_dir = settings.data_dir / "cli_jobs" / job_id

    print(f"[*] Đang cắt frame & phân tích video: {video_path.name} ...")
    result = run_review_pipeline(
        settings=settings,
        video_path=video_path,
        job_dir=job_dir,
        reference_images=ref_paths,
        product_name=args.name,
        product_size_spec=args.size,
        input_notes=args.notes,
    )

    print("\n" + "=" * 60)
    print(format_report_text(result))
    print("=" * 60)
    print(f"[+] Contact sheet: {result.contact_sheet_path}")
    print(f"[+] JSON report:   {result.report_json_path}")
    for row in result.comparisons:
        if "image" in row:
            print(f"[+] {row['timestamp']}  {job_dir / row['image']}")


if __name__ == "__main__":
    main()
