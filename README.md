# AI Video Review & TikTok Policy Checker (Telegram Bot + CLI)

Hệ thống tự động cắt frame video AI, đối chiếu kích cỡ & mẫu mã với ảnh sản phẩm đầu vào, và rà soát thoại/chữ/hình ảnh theo chính sách TikTok & TikTok Shop trước khi đăng.

## 1. Cài đặt

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Mở `.env` và điền:
- `GEMINI_API_KEY`: Lấy tại Google AI Studio
- `TELEGRAM_BOT_TOKEN`: Lấy từ `@BotFather` trên Telegram

## 2. Chạy thử bằng CLI (không cần Telegram)

```powershell
python cli_review.py --video "duong_dan_video.mp4" --ref "anh_san_pham_goc.jpg" --name "Bình giữ nhiệt" --size "Dung tích 500ml, cao 22cm"
```

## 3. Chạy Telegram Bot

```powershell
python -m bot.telegram_bot
```

Quy trình trên Telegram:
1. Gửi ảnh sản phẩm gốc (có thể kèm chú thích kích cỡ).
2. Gửi mô tả kích cỡ / kịch bản đầu vào (nếu muốn).
3. Gửi video AI -> Bot tự cắt frame (Contact Sheet) + trả báo cáo chi tiết lỗi kích cỡ & lỗi chính sách TikTok.
# review-video-a
