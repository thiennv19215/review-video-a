"""Reconcile SKU measurements with OCR, speech and sampled silhouettes."""
import re
from collections import defaultdict
from decimal import Decimal

from core.analyzer import ProductFidelityIssue
from core.vision import comparison, measure

VALUE = re.compile(
    r"(?:(chiều cao|cao|dài|rộng|ngang|đường kính|dày|sâu)\s*[:=]?\s*)?"
    r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*(mm|cm|ml|lít|lit|l|kg|gam|g|m)\b", re.I)
UNITS = {"ml": ("dung tích", 1), "l": ("dung tích", 1000), "lít": ("dung tích", 1000),
         "lit": ("dung tích", 1000), "g": ("khối lượng", 1), "gam": ("khối lượng", 1),
         "kg": ("khối lượng", 1000), "mm": ("", 1), "cm": ("", 10), "m": ("", 1000)}


def quantities(text):
    for match in VALUE.finditer(text.lower()):
        axis, number, unit = match.groups()
        kind, factor = UNITS[unit]
        kind = kind or {"chiều cao": "cao", "ngang": "rộng"}.get(axis, axis)
        if kind:
            yield kind, Decimal(number.replace(",", ".")) * factor, match.group()


def reference_spec(report, refs, supplied):
    manual = {kind for kind, _, _ in quantities(supplied)}
    options = defaultdict(dict)
    for view in report.views:
        if view.image_id in refs:
            for kind, value, raw in quantities(view.label):
                if kind not in manual:
                    options[kind][value] = (view.image_id, raw)
    parts = [supplied] if manual else []
    notes = [f"Bạn nhập · {supplied}"] if manual else []
    for kind, values in options.items():
        if len(values) == 1:
            source, raw = next(iter(values.values()))
            parts.append(raw)
            notes.append(f"Ảnh {source} · {raw}")
        else:
            notes.append(f"Có nhiều giá trị {kind}. Đã bỏ qua, hãy ghi rõ trong chú thích.")
            if report.verdict == "PASS":
                report.verdict = "WARNING"
    if not parts:
        notes.append("Chưa đọc được số đo chuẩn. Có thể bổ sung ảnh thông số hoặc chú thích.")
    return ", ".join(parts), notes


def compare_product(report, refs, frames, spec, settings, folder):
    expected = defaultdict(dict)
    for kind, value, raw in quantities(spec):
        expected[kind][value] = raw
    views = {v.image_id: v for v in report.views}
    rows, seen = [], set()

    def warn(ts, description, fix, category="INPUT_MISMATCH"):
        report.product_issues.append(ProductFidelityIssue(
            timestamp=ts, issue_type=category, severity="MEDIUM",
            description=description, fix_suggestion=fix))
        if report.verdict == "PASS":
            report.verdict = "WARNING"

    def check(ts, source, text, quote):
        for kind, value, raw in quantities(text):
            key = (ts, source, kind, value)
            if kind not in expected or value in expected[kind] or key in seen:
                continue
            seen.add(key)
            standard = " / ".join(expected[kind].values())
            warn(ts, f'{source} “{quote[:140]}” ({raw}) khác SKU {standard}.',
                 "Kiểm tra lại đúng phiên bản và sửa thông số nếu cần.")

    for claim in report.claims:
        check(claim.timestamp, "Thoại" if claim.source == "DIALOGUE" else "Chữ",
              claim.measurement, claim.quote)
    for source, text in [("Thoại", report.transcript), ("Chữ", " | ".join(report.on_screen_texts))]:
        for kind, value, raw in quantities(text):
            if not any(k[1:] == (source, kind, value) for k in seen):
                check("Chưa rõ mốc", source, raw, raw)

    samples = {}
    previous = {}
    for frame in frames:
        ts = frame.timestamp_label
        view = views.get(f"F{frame.index}")
        row = {"timestamp": ts, "frame": frame.index, "status": "Chưa đủ dữ liệu"}
        rows.append(row)
        if not view:
            continue
        check(ts, "OCR", view.label, view.label)
        rid = view.reference_id
        if rid not in refs or not view.usable:
            continue
        if rid not in samples:
            samples[rid] = measure(refs[rid], views.get(rid), settings.advanced_vision)
        sample = samples[rid]
        if sample is None:
            continue
        current = measure(frame.path, view, settings.advanced_vision)
        if current is None:
            continue
        change = 100 * (current[2]/sample[2]-1)
        alert = abs(change) >= settings.ratio_threshold
        if alert:
            warn(ts, f"Tỷ lệ dài/ngắn {current[2]:.2f} so với {rid} {sample[2]:.2f} ({change:+.1f}%).",
                 "Kiểm tra đường viền và góc máy trước khi sửa hình dáng.", "SHAPE_DISTORTION")
        if rid in previous:
            last_ts, ratio = previous[rid]
            drift = 100 * (current[2]/ratio-1)
            row["change_from_previous_pct"] = round(drift, 2)
            if abs(drift) >= settings.ratio_threshold:
                alert = True
                warn(ts, f"Tỷ lệ dài/ngắn thay đổi {drift:+.1f}% từ {last_ts}.",
                     "Xem lại chuyển cảnh, góc quay và biến dạng.", "SHAPE_DISTORTION")
        previous[rid] = ts, current[2]
        caption = f"{rid} {sample[2]:.2f} | {ts} {current[2]:.2f} | {change:+.1f}%"
        if current[3] is not None:
            similarity = round(float(sample[3] @ current[3]), 3)
            row["dino_cosine"] = similarity
            caption += f" | DINOv2 cosine {similarity:.3f}"
        path = folder / f"compare_{frame.index:03}.jpg"
        comparison(sample, current, path, caption, alert)
        row.update(status="Cần xem lại" if alert else "Đã đo", reference=rid,
                   ratio=round(current[2], 4), reference_ratio=round(sample[2], 4),
                   delta_pct=round(change, 2), image=path.name, alert=alert)
    if refs and not any("image" in r for r in rows):
        warn("Toàn video", "Không có cặp ảnh đủ rõ để đo tỷ lệ.",
             "Bổ sung ảnh trọn sản phẩm cùng góc quay, có khoảng trống quanh vật.")
    return rows
