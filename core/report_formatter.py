"""Shared pipeline runner and human-readable report formatter."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from config import Settings
from core.product_check import compare_product, reference_spec
from core.analyzer import ReviewReport, analyze_video_with_gemini
from core.video_processor import (
    ExtractedFrame,
    VideoMetadata,
    build_contact_sheet,
    extract_frames,
    inspect_video,
)


@dataclass
class ReviewResult:
    job_dir: Path
    metadata: VideoMetadata
    frames: list[ExtractedFrame]
    contact_sheet_path: Path | None
    report: ReviewReport
    report_json_path: Path
    comparisons: list[dict]
    spec_notes: list[str]


def run_review_pipeline(
    settings: Settings,
    video_path: Path,
    job_dir: Path,
    reference_images: list[Path] | None = None,
    product_name: str = "",
    product_size_spec: str = "",
    input_notes: str = "",
) -> ReviewResult:
    """Cut frames, inspect metadata, analyze with Gemini, and persist report.json."""
    job_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = job_dir / "frames"

    refs = {f"R{i}": path for i, path in enumerate(reference_images or [], 1)}
    for path in refs.values():
        if not path.is_file():
            raise FileNotFoundError(f"Thiếu ảnh mẫu {path}")
    if not 0 < settings.ratio_threshold <= 100:
        raise ValueError("RATIO_THRESHOLD_PCT phải lớn hơn 0 và tối đa 100.")
    meta = inspect_video(video_path)
    frames = extract_frames(
        video_path=video_path,
        output_dir=frames_dir,
        duration_sec=meta.duration_sec,
        max_frames=settings.max_frames_extract,
    )
    contact_sheet_path = build_contact_sheet(
        frames=frames,
        output_path=job_dir / "contact_sheet.jpg",
    )

    report = analyze_video_with_gemini(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        video_path=video_path,
        meta=meta,
        reference_images=reference_images,
        product_name=product_name,
        product_size_spec=product_size_spec,
        input_notes=input_notes,
        frames=frames,
    )

    spec, spec_notes = reference_spec(report, refs, product_size_spec.strip() or product_name.strip())
    comparisons = compare_product(report, refs, frames, spec, settings, job_dir)
    if report.verdict == "PASS" and (report.product_issues or report.policy_violations):
        report.verdict = "WARNING"
    report_json_path = job_dir / "report.json"
    payload = {
        "sku": spec,
        "spec_notes": spec_notes,
        "product_name": product_name,
        "references": {key: path.name for key, path in refs.items()},
        "comparisons": comparisons,
        "ratio_threshold_pct": settings.ratio_threshold,
        "vision": "SAM2 + DINOv2" if settings.advanced_vision else "GrabCut",
        "metadata": {
            "width": meta.width,
            "height": meta.height,
            "duration_sec": meta.duration_sec,
            "fps": meta.fps,
            "has_audio": meta.has_audio,
            "file_size_mb": meta.file_size_mb,
            "aspect_ratio": meta.aspect_ratio,
            "is_tiktok_9_16": meta.is_tiktok_9_16,
            "tech_warnings": meta.tech_warnings,
        },
        "report": report.model_dump(),
    }
    report_json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    return ReviewResult(
        job_dir=job_dir,
        metadata=meta,
        frames=frames,
        contact_sheet_path=contact_sheet_path,
        report=report,
        report_json_path=report_json_path,
        comparisons=comparisons,
        spec_notes=spec_notes,
    )


def format_report_text(result: ReviewResult) -> str:
    """Format ReviewResult into a clean Vietnamese report for Telegram or CLI."""
    r = result.report
    m = result.metadata
    verdict_icon = {"PASS": "✅ Chưa phát hiện rủi ro", "WARNING": "⚠️ CẦN LƯU Ý", "FAIL": "❌ KHÔNG ĐẠT / RỦI RO CAO"}.get(
        r.verdict, r.verdict
    )

    lines: list[str] = [
        f"{verdict_icon}",
        f"• Điểm AI trước đối chiếu bổ sung: {r.overall_score}/100",
        f"• Khớp kích cỡ & mẫu SP: {r.product_size_match_score}/100",
        f"• An toàn chính sách TikTok: {r.tiktok_safety_score}/100",
        "",
        f"📐 Kỹ thuật video: {m.aspect_ratio} | {m.duration_sec}s | {m.fps} fps | {m.file_size_mb} MB",
    ]
    if m.tech_warnings:
        for w in m.tech_warnings:
            lines.append(f"  - ⚠️ {w}")

    lines.extend(["", "📋 Thông số đối chiếu", *result.spec_notes])
    measured = [row for row in result.comparisons if "image" in row]
    lines.extend(["", f"📏 Đo được tỷ lệ ở {len(measured)}/{len(result.frames)} khung hình.",
                  "Tỷ lệ ảnh không xác nhận kích thước thật theo cm."])
    for row in measured:
        lines.append(f"[{row['timestamp']}] {row['reference']} · {row['delta_pct']:+.1f}% · {row['status']}")
    lines.extend(["", f"📝 Nhận xét riêng của AI: {r.summary}"])

    if r.product_issues:
        lines.append("")
        lines.append("📦 LỖI KÍCH CỠ / SAI LỆCH SẢN PHẨM:")
        for idx, issue in enumerate(r.product_issues, 1):
            lines.append(
                f"{idx}. [{issue.timestamp}] ({issue.severity} - {issue.issue_type})\n"
                f"   • Lỗi: {issue.description}\n"
                f"   • Cách sửa: {issue.fix_suggestion}"
            )
    else:
        lines.append("")
        lines.append("📦 Chưa ghi nhận thêm cảnh báo sản phẩm.")

    if r.policy_violations:
        lines.append("")
        lines.append("🚨 CẢNH BÁO CHÍNH SÁCH TIKTOK:")
        for idx, v in enumerate(r.policy_violations, 1):
            lines.append(
                f"{idx}. [{v.timestamp}] ({v.severity} - {v.source})\n"
                f"   • Phát hiện: {v.quote_or_detail}\n"
                f"   • Quy tắc: {v.policy_rule}\n"
                f"   • Gợi ý sửa: {v.safe_rewrite}"
            )
    else:
        lines.append("")
        lines.append("🛡️ Chính sách TikTok: Không phát hiện từ khóa/hình ảnh vi phạm.")

    if r.transcript and r.transcript.lower() != "không có lời thoại":
        short_tr = r.transcript if len(r.transcript) <= 500 else r.transcript[:500] + "..."
        lines.extend(["", f"🎙️ Thoại trích xuất:\n\"{short_tr}\""])

    if r.action_items:
        lines.append("")
        lines.append("🔧 VIỆC CẦN LÀM TRƯỚC KHI ĐĂNG:")
        for item in r.action_items:
            lines.append(f"• {item}")

    return "\n".join(lines)
