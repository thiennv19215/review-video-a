"""Telegram Bot: nhận ảnh sản phẩm gốc + thông số đầu vào + video AI, tự cắt frame & báo lỗi TikTok."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from telegram import Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from config import Settings
from core.catalog import lookup
from core.report_formatter import run_review_pipeline
from bot.panels import GUIDE, WELCOME, menu, open_report, save_panel

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


@dataclass
class UserSession:
    reference_images: list[Path] = field(default_factory=list)
    product_name: str = ""
    product_size_spec: str = ""
    input_notes: str = ""


USER_SESSIONS: dict[tuple[int, int], UserSession] = {}
ALBUMS: dict[tuple[int, int, str], dict[int, Update]] = {}
REVIEW_LOCK = asyncio.Lock()


def _get_session(update: Update) -> UserSession:
    key = (update.effective_chat.id, update.effective_user.id)
    return USER_SESSIONS.setdefault(key, UserSession())


def _is_allowed(settings: Settings, user_id: int) -> bool:
    if not settings.allowed_user_ids:
        return True
    return user_id in settings.allowed_user_ids


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    settings = context.bot_data["settings"]
    owner = query.from_user.id
    if not _is_allowed(settings, owner) or not query.message:
        await query.answer("Bạn không có quyền mở mục này.", show_alert=True)
        return
    _, action, key = query.data.split(":")
    if action not in {"guide", "sample", "new"}:
        await open_report(query, settings, action, key)
        return
    if str(owner) != key:
        await query.answer("Gửi /start để mở menu của bạn.", show_alert=True)
        return
    await query.answer()
    if action == "guide":
        await query.message.reply_text(GUIDE, parse_mode="HTML", reply_markup=menu(owner))
    elif action == "sample":
        await query.message.reply_text(sample_text(_get_session(update)), reply_markup=menu(owner))
    else:
        USER_SESSIONS[query.message.chat_id, owner] = UserSession()
        await query.message.reply_text("Đã mở phiên mới. Gửi ảnh và video chung một album nhé.",
                                       reply_markup=menu(owner))


def sample_text(sess):
    return (f"Mẫu dùng khi gửi riêng · {len(sess.reference_images)} ảnh\n"
            f"Sản phẩm · {sess.product_name or 'Chưa nhập'}\n"
            f"Quy cách · {sess.product_size_spec or 'Đọc từ ảnh nếu có'}\n"
            f"Ghi chú · {sess.input_notes or 'Chưa có'}")[:3500]


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    settings: Settings = context.bot_data["settings"]
    user = update.effective_user
    if not user or not _is_allowed(settings, user.id) or not update.message:
        return

    text = GUIDE if update.message.text.split()[0].split("@")[0] == "/help" else WELCOME
    await update.message.reply_text(text, parse_mode="HTML", reply_markup=menu(user.id))


async def cmd_sku(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or not update.message or not _is_allowed(context.bot_data["settings"], user.id):
        return
    if not context.args:
        await update.message.reply_text("Ví dụ /sku B01 cao 22 cm, 500 ml")
        return
    sess = _get_session(update)
    if len(context.args) == 1:
        if not context.bot_data["settings"].allowed_user_ids:
            await update.message.reply_text("Đặt ALLOWED_TELEGRAM_USER_IDS để dùng danh mục riêng.")
            return
        try:
            name, size, refs = lookup(context.args[0])
        except ValueError as exc:
            await update.message.reply_text(str(exc))
            return
        USER_SESSIONS[update.effective_chat.id, user.id] = UserSession(refs, name, size)
        await update.message.reply_text(f"Đã nạp {name} · {size} · {len(refs)} ảnh")
        return
    sess.product_size_spec = " ".join(context.args)
    sess.product_name = ""
    await update.message.reply_text(f"Đã đặt SKU chuẩn {sess.product_size_spec}")


async def cmd_new(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    settings: Settings = context.bot_data["settings"]
    user = update.effective_user
    if not user or not _is_allowed(settings, user.id) or not update.message:
        return

    USER_SESSIONS[update.effective_chat.id, user.id] = UserSession()
    await update.message.reply_text("🔄 Đã reset phiên mới! Hãy gửi ảnh sản phẩm gốc hoặc video mới.")


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    settings: Settings = context.bot_data["settings"]
    user = update.effective_user
    if not user or not _is_allowed(settings, user.id) or not update.message:
        return

    await update.message.reply_text(sample_text(_get_session(update)), reply_markup=menu(user.id))


async def _download_photo(update: Update, settings: Settings) -> Path:
    user = update.effective_user
    photo = update.message.photo[-1]
    tg_file = await photo.get_file()

    ref_dir = settings.data_dir / "telegram_refs" / str(user.id)
    ref_dir.mkdir(parents=True, exist_ok=True)
    img_path = ref_dir / f"ref_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}.jpg"
    await tg_file.download_to_drive(custom_path=str(img_path))
    return img_path


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    sess = _get_session(update)
    sess.reference_images.append(await _download_photo(update, context.bot_data["settings"]))

    if update.message.caption:
        caption = update.message.caption.strip()
        if not sess.product_size_spec:
            sess.product_size_spec = caption
        else:
            sess.input_notes = f"{sess.input_notes}\n{caption}".strip()

    await update.message.reply_text(
        f"📸 Đã lưu ảnh sản phẩm gốc (#{len(sess.reference_images)}). "
        f"Bạn có thể gửi thêm ảnh/mô tả kích cỡ hoặc gửi VIDEO AI ngay bây giờ."
    )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    settings: Settings = context.bot_data["settings"]
    user = update.effective_user
    if not user or not _is_allowed(settings, user.id) or not update.message or not update.message.text:
        return

    sess = _get_session(update)
    text = update.message.text.strip()
    if not sess.product_name and len(text) <= 80:
        sess.product_name = text
    elif not sess.product_size_spec:
        sess.product_size_spec = text
    else:
        sess.input_notes = f"{sess.input_notes}\n{text}".strip()

    await update.message.reply_text(
        "📝 Đã ghi nhận thông tin đầu vào sản phẩm. Giờ hãy gửi VIDEO AI để tôi cắt frame & kiểm tra!"
    )


async def handle_media(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    settings: Settings = context.bot_data["settings"]
    user = update.effective_user
    if not user or not _is_allowed(settings, user.id) or not update.message:
        return

    msg = update.message
    if msg.media_group_id:
        key = (msg.chat_id, user.id, msg.media_group_id)
        group = ALBUMS.setdefault(key, {})
        group[msg.message_id] = update
        if len(group) == 1:
            context.application.create_task(_process_album(key, group, settings), update=update)
        return
    if msg.photo:
        await handle_photo(update, context)
        return
    sess = _get_session(update)
    snapshot = UserSession(list(sess.reference_images), sess.product_name,
                           sess.product_size_spec, sess.input_notes)
    if msg.caption:
        snapshot.input_notes += "\n" + msg.caption
    context.application.create_task(_review_video(update, settings, snapshot), update=update)


async def _process_album(key, group, settings: Settings) -> None:
    # Telegram delivers each item separately without an end-of-album event.
    while True:
        count = len(group)
        await asyncio.sleep(2)
        if count == len(group):
            break
    ALBUMS.pop(key, None)
    items = [group[i] for i in sorted(group)]
    photos = [u for u in items if u.message.photo]
    videos = [u for u in items if not u.message.photo]
    first = items[0]
    caption = "\n".join(u.message.caption.strip() for u in items if u.message.caption)
    if not photos:
        await first.message.reply_text("Album thiếu ảnh mẫu. Hãy gửi chung ảnh và video của một sản phẩm.")
        return
    try:
        refs = [await _download_photo(u, settings) for u in photos]
    except Exception:
        logger.exception("Album photo download failed")
        await first.message.reply_text("Không tải đủ ảnh mẫu. Bạn gửi lại cả album nhé.")
        return
    if not videos:
        sess = _get_session(first)
        sess.reference_images.extend(refs)
        sess.product_size_spec = "\n".join(filter(None, [sess.product_size_spec, caption]))
        await first.message.reply_text(f"Đã lưu {len(refs)} ảnh. Bạn gửi tiếp video nhé.")
        return
    sess = UserSession(reference_images=refs, product_size_spec=caption)
    for index, video in enumerate(videos, 1):
        await _review_video(video, settings, sess, f"Album {len(refs)} ảnh · Video {index}/{len(videos)}")


async def _review_video(update: Update, settings: Settings, sess: UserSession,
                        title: str = "Video") -> None:
    queued = None
    if REVIEW_LOCK.locked():
        queued = await update.message.reply_text(f"{title} · Đang chờ lượt kiểm tra.", do_quote=True)
    async with REVIEW_LOCK:
        await _run_video(update, settings, sess, title, queued)


async def _run_video(update: Update, settings: Settings, sess: UserSession, title: str, queued) -> None:
    user = update.effective_user
    media = update.message.video or update.message.document
    if not media:
        return

    if update.message.document and not (update.message.document.mime_type or "").startswith("video/"):
        await update.message.reply_text("⚠️ File bạn gửi không phải định dạng video.")
        return

    loading = f"{title} · 1/3\nĐang tải video…"
    status_msg = queued or await update.message.reply_text(loading, do_quote=True)
    if queued:
        await status_msg.edit_text(loading)

    job_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    job_dir = settings.data_dir / "telegram_jobs" / str(user.id) / job_id
    job_dir.mkdir(parents=True, exist_ok=True)
    video_path = job_dir / "input_video.mp4"

    try:
        tg_file = await media.get_file()
        await tg_file.download_to_drive(custom_path=str(video_path))

        await status_msg.edit_text(f"{title} · 2/3\nĐang đọc thông số và đối chiếu {len(sess.reference_images)} ảnh mẫu…")
        result = await asyncio.to_thread(
            run_review_pipeline,
            settings,
            video_path,
            job_dir,
            list(sess.reference_images),
            sess.product_name,
            sess.product_size_spec,
            sess.input_notes,
        )

        await status_msg.edit_text(f"{title} · 3/3\nĐang tổng hợp kết quả…")
        summary, buttons = save_panel(result, title, update.message.chat_id)
        await status_msg.edit_text(summary, parse_mode="HTML", reply_markup=buttons)
    except Exception as exc:
        logger.exception("Error processing video")
        reason = ("Chưa cấu hình Gemini. Hãy kiểm tra GEMINI_API_KEY trong .env."
                  if "GEMINI_API_KEY" in str(exc) else
                  "Kiểm tra lại tệp video, kết nối mạng và cấu hình bot rồi gửi lại.")
        await status_msg.edit_text(f"{title} · Chưa thể hoàn tất\n{reason}", reply_markup=menu(user.id))


def main() -> None:
    settings = Settings.load()
    if not settings.telegram_bot_token or settings.telegram_bot_token == "your_telegram_bot_token_here":
        raise SystemExit("Vui lòng điền TELEGRAM_BOT_TOKEN trong file .env trước khi chạy bot.")

    app = Application.builder().token(settings.telegram_bot_token).build()
    app.bot_data["settings"] = settings

    app.add_handler(CallbackQueryHandler(
        on_button, pattern=r"^rv:(?:guide|sample|new|p[0-9]+|photos|sheet|json):[0-9_]+$"))
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_start))
    app.add_handler(CommandHandler("new", cmd_new))
    app.add_handler(CommandHandler("sku", cmd_sku))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(MessageHandler(filters.PHOTO | filters.VIDEO | filters.Document.VIDEO, handle_media))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    logger.info("Telegram Bot đang chạy (polling)...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
