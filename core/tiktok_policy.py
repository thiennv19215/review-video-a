"""TikTok & TikTok Shop (VN) policy ruleset and deterministic keyword scanner."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class PolicyRule:
    category: str
    severity: str  # "HIGH" | "MEDIUM" | "LOW"
    pattern: str
    reason: str
    suggestion: str


TIKTOK_POLICY_RULES: list[PolicyRule] = [
    PolicyRule(
        category="Cam kết tuyệt đối / Phóng đại",
        severity="HIGH",
        pattern=r"\b(cam kết 100%|hiệu quả 100%|chắc chắn khỏi|dứt điểm|vĩnh viễn|tuyệt đối an toàn|thần dược|tốt nhất thế giới|số 1 việt nam)\b",
        reason="TikTok Shop cấm khẳng định hiệu quả tuyệt đối 100% hoặc dùng từ ngữ phóng đại không kiểm chứng.",
        suggestion="Đổi thành: 'hỗ trợ cải thiện', 'phù hợp cho...', 'theo trải nghiệm thực tế'.",
    ),
    PolicyRule(
        category="Y tế / Chữa bệnh (Sản phẩm thường)",
        severity="HIGH",
        pattern=r"\b(chữa bệnh|điều trị dứt|trị tận gốc|chữa khỏi|ngừa ung thư|giảm cân cấp tốc|tan mỡ tức thì|trắng bật tông sau 1 lần)\b",
        reason="Sản phẩm thông thường/mỹ phẩm/TPCN không được phép gán công dụng điều trị bệnh hoặc tác dụng tức thì.",
        suggestion="Dùng ngôn ngữ mô tả chăm sóc/hỗ trợ: 'hỗ trợ làm sạch', 'giúp da trông sáng hơn', 'hỗ trợ vóc dáng'.",
    ),
    PolicyRule(
        category="Điều hướng ra ngoài nền tảng",
        severity="HIGH",
        pattern=r"\b(zalo|facebook|fb|shopee|lazada|tiki|inbox|nhắn tin riêng|kết bạn|số điện thoại|sđt|0\d{8,9}|link bio)\b",
        reason="TikTok bóp tương tác hoặc khóa giỏ hàng nếu thoại/chữ điều hướng người dùng rời khỏi TikTok.",
        suggestion="Hướng dẫn bấm trực tiếp vào 'giỏ hàng góc trái màn hình' hoặc 'link sản phẩm gắn trên video'.",
    ),
    PolicyRule(
        category="Từ ngữ nhạy cảm / Bị hạn chế",
        severity="MEDIUM",
        pattern=r"\b(giết|chết chóc|ma túy|cờ bạc|cá độ|lừa đảo|hàng giả|hàng nhái|fake|rep 1:1)\b",
        reason="Từ khóa nhạy cảm thuộc danh sách kiểm duyệt tự động của TikTok Community Guidelines.",
        suggestion="Tránh nhắc trực tiếp các từ nhạy cảm; dùng cách diễn đạt trung tính hoặc mô tả tính năng chính hãng.",
    ),
    PolicyRule(
        category="Kêu gọi giật gân / Giá sốc giả",
        severity="MEDIUM",
        pattern=r"\b(miễn phí 0đ|giá rẻ nhất thị trường|mua ngay kẻo hết hôm nay|chỉ còn 1 suất)\b",
        reason="Dễ bị đánh lỗi 'tạo cảm giác khan hiếm giả tạo' hoặc 'gây hiểu lầm về giá' trên TikTok Shop.",
        suggestion="Nêu rõ 'đang có ưu đãi trong giỏ hàng' hoặc 'kiểm tra giá trực tiếp tại giỏ hàng'.",
    ),
]


TIKTOK_POLICY_PROMPT_GUIDE = """
QUY TẮC CHÍNH SÁCH TIKTOK & TIKTOK SHOP VIỆT NAM CẦN KIỂM TRA:
1. Sai lệch sản phẩm & kích cỡ (Misleading Product / AI Hallucination):
   - Kích thước sản phẩm trong video AI có bị phóng đại quá to hoặc thu nhỏ bất thường so với ảnh gốc / kích thước thực tế / tỷ lệ bàn tay người cầm không?
   - Hình dáng, màu sắc, tem nhãn, logo, số lượng chi tiết sản phẩm có bị AI bóp méo (biến dạng) so với ảnh đầu vào không?
2. Thoại & Chữ trên màn hình vi phạm chính sách:
   - Cam kết tuyệt đối: "100%", "dứt điểm", "trị tận gốc", "vĩnh viễn", "thần thánh", "nhất Việt Nam".
   - Tuyên bố y tế/mỹ phẩm quá mức: chữa bệnh, giảm cân cấp tốc, trắng da tức thì, trước-sau (before/after) phi thực tế.
   - Điều hướng ngoài nền tảng: nhắc Zalo, Facebook, Shopee, Lazada, SĐT, mã QR, link ngoài.
   - Hàng giả/nhái: nhắc "rep 1:1", "super fake", logo thương hiệu lớn không phép.
3. Hình ảnh & Kỹ thuật TikTok:
   - Watermark / logo nền tảng khác hoặc app AI (CapCut, Douyin, Sora, Runway, Kling, Veo...) dính trên video.
   - Nội dung hở hang quá mức, bạo lực, máu me, vũ khí, trẻ em không an toàn.
   - Chữ/sản phẩm quan trọng bị che bởi vùng UI TikTok (20% dưới cùng: caption/nhạc; cạnh phải: nút tym/comment/giỏ hàng; 10% trên cùng).
""".strip()


@dataclass
class KeywordHit:
    category: str
    severity: str
    matched_text: str
    reason: str
    suggestion: str


def scan_text_for_policy(text: str) -> list[KeywordHit]:
    """Run deterministic regex policy checks on transcript or on-screen text."""
    if not text:
        return []
    hits: list[KeywordHit] = []
    seen: set[tuple[str, str]] = set()
    for rule in TIKTOK_POLICY_RULES:
        for match in re.finditer(rule.pattern, text, flags=re.IGNORECASE):
            matched = match.group(0).strip()
            key = (rule.category, matched.lower())
            if key in seen:
                continue
            seen.add(key)
            hits.append(
                KeywordHit(
                    category=rule.category,
                    severity=rule.severity,
                    matched_text=matched,
                    reason=rule.reason,
                    suggestion=rule.suggestion,
                )
            )
    return hits
