"""Telegram cards and navigation for a single review."""
import json
from html import escape
from textwrap import shorten

from telegram import InlineKeyboardButton as Button, InlineKeyboardMarkup as Keyboard
from telegram.error import BadRequest

from core.report_formatter import format_report_text


def menu(owner):
    return Keyboard([[
        Button("Cách gửi ảnh và video", callback_data=f"rv:guide:{owner}"),
        Button("Mẫu đang lưu", callback_data=f"rv:sample:{owner}"),
    ], [Button("＋ Sản phẩm mới", callback_data=f"rv:new:{owner}")]])


WELCOME = (
    "<b>Kiểm tra video bán hàng</b>\n"
    "Đối chiếu sản phẩm trước khi đăng TikTok Shop.\n\n"
    "<b>Gửi một album cho mỗi sản phẩm</b>\n"
    "Nhấn 📎, chọn ảnh gốc và video, rồi gửi chung. "
    "Thêm ảnh bảng kích thước nếu có.\n\n"
    "Bot sẽ chỉ ra cảnh cần xem lại và gợi ý cách sửa."
)

GUIDE = (
    "<b>Chuẩn bị ảnh đối chiếu</b>\n\n"
    "1. Chọn ảnh thấy trọn sản phẩm, góc chụp gần với video.\n"
    "2. Thêm ảnh ghi số đo hoặc ghi vào chú thích, ví dụ "
    "<code>cao 22 cm, đường kính 7 cm, 500 ml</code>.\n"
    "3. Chọn thêm video và bật gửi theo nhóm. Mỗi video có báo cáo riêng.\n\n"
    "<b>Gửi từng tin</b>\n"
    "Gửi ảnh, chờ xác nhận rồi gửi video. Dùng /sku để đặt quy cách. "
    "Album có cả ảnh và video luôn dùng ảnh riêng của album."
)


def save_panel(result, title, chat_id):
    report = result.report
    rows = sorted((r for r in result.comparisons if "image" in r),
                  key=lambda r: (r["alert"], abs(r["delta_pct"])), reverse=True)
    issues = [(i.severity, i.timestamp, i.description, i.fix_suggestion)
              for i in report.product_issues]
    issues.extend((v.severity, v.timestamp, v.policy_rule, v.safe_rewrite)
                  for v in report.policy_violations)
    issues.sort(key=lambda i: ["HIGH", "MEDIUM", "LOW"].index(i[0]))
    verdict = {"FAIL": "🔴 Rủi ro cao", "WARNING": "🟠 Cần xem lại",
               "PASS": "🟢 Chưa phát hiện rủi ro"}[report.verdict]
    if issues and report.verdict == "PASS":
        verdict = "🟠 Cần xem lại"
    lines = [f"<b>{verdict}</b>", f"{escape(title)} · {result.metadata.duration_sec:g} giây", "",
             f"<b>{len(report.product_issues)}</b> cảnh báo sản phẩm   ·   "
             f"<b>{len(report.policy_violations)}</b> cảnh báo chính sách",
             f"Đo được tỷ lệ ở {len(rows)}/{len(result.frames)} khung hình."]
    if issues:
        lines.extend(["", "<b>Ưu tiên kiểm tra</b>"])
        for _, ts, problem, fix in issues[:2]:
            lines.append(f"<b>{escape(ts[:25])}</b>  {escape(shorten(problem, 145))}")
            if fix:
                lines.append("→ " + escape(shorten(fix, 120)))
    else:
        lines.extend(["", escape(shorten(report.summary, 280))])
    lines.extend(["", "<b>Thông số đối chiếu</b>", escape(shorten(" · ".join(result.spec_notes), 210)),
                  "<i>Tỷ lệ hình ảnh không xác nhận kích thước thật theo cm.</i>"])
    details = format_report_text(result)
    pages = []
    while details:
        cut = details.rfind("\n", 0, 1800) if len(details) > 1800 else len(details)
        cut = cut if cut > 600 else 1800
        pages.append(details[:cut])
        details = details[cut:].lstrip()
    data = dict(chat=chat_id, summary="\n".join(lines), pages=pages, images=rows,
                sheet=bool(result.contact_sheet_path))
    (result.job_dir / "panel.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
    return panel(data, result.job_dir.name)


def panel(data, job, page=0):
    def button(label, action):
        return Button(label, callback_data=f"rv:{action}:{job}")
    if page:
        total = len(data["pages"])
        text = f"<b>Chi tiết · {page}/{total}</b>\n\n" + escape(data["pages"][page-1])
        nav = [button("Tóm tắt", "p0")]
        if page > 1:
            nav.insert(0, button("‹ Trước", f"p{page-1}"))
        if page < total:
            nav.append(button("Tiếp ›", f"p{page+1}"))
        return text, Keyboard([nav])
    main = [button("Xem chi tiết", "p1")]
    if data["images"]:
        main.append(button("Ảnh đối chiếu", "photos"))
    extra = [button("Tải JSON", "json")]
    if data["sheet"]:
        extra.insert(0, button("Tổng quan video", "sheet"))
    return data["summary"], Keyboard([main, extra])


async def open_report(query, settings, action, job):
    folder = settings.data_dir / "telegram_jobs" / str(query.from_user.id) / job
    try:
        data = json.loads((folder / "panel.json").read_text(encoding="utf8"))
        if data["chat"] != query.message.chat_id:
            raise ValueError
    except (OSError, ValueError, KeyError):
        await query.answer("Báo cáo không còn hoặc thuộc cuộc trò chuyện khác.", show_alert=True)
        return
    await query.answer()
    try:
        if action.startswith("p") and action[1:].isdigit():
            page = int(action[1:])
            if page <= len(data["pages"]):
                text, keys = panel(data, job, page)
                await query.edit_message_text(text, parse_mode="HTML", reply_markup=keys)
        elif action == "photos":
            for row in data["images"][:3]:
                await query.message.reply_photo(
                    photo=folder / row["image"], do_quote=True,
                    caption=f"{row['timestamp']} · Mẫu {row['reference']} bên trái, video bên phải\n"
                            f"Tỷ lệ dài/ngắn lệch {row['delta_pct']:+.1f}% · {row['status']}")
        elif action == "sheet":
            await query.message.reply_photo(photo=folder / "contact_sheet.jpg", do_quote=True)
        elif action == "json":
            await query.message.reply_document(document=folder / "report.json", do_quote=True)
    except OSError:
        await query.message.reply_text("Không tìm thấy tệp đã lưu. Hãy gửi lại album.")
    except BadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            raise
