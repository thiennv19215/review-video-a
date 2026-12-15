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

Gõ `/start` để mở menu, xem mẫu đang lưu hoặc bắt đầu với sản phẩm mới.
Mỗi video có một tin nhắn cập nhật tiến trình và tóm tắt hai cảnh báo ưu tiên.
Chọn **Xem chi tiết** để lật trang, **Ảnh đối chiếu** để xem các cặp ảnh đo được,
**Tổng quan video** để xem các khung hình hoặc **Tải JSON** để lưu báo cáo.

**Gửi một lần trên Telegram** — Chọn ảnh gốc, ảnh thông số và một hoặc nhiều video
của cùng một phiên bản sản phẩm. Bật gửi theo nhóm (album) rồi nhấn Gửi.
Không cần lệnh hay SKU. Bot chờ khoảng 2–4 giây để gom tin, chỉ dùng ảnh trong
album đó và gửi báo cáo riêng cho từng video. Ghi số đo vào chú thích để ưu tiên
trên số đọc từ ảnh. Báo cáo ghi nguồn R1, R2… theo thứ tự ảnh. Nếu ảnh có số đo
mâu thuẫn, bot bỏ qua chiều đó. Nếu chỉ gửi album ảnh, chờ bot xác nhận trước khi gửi video.

Quy trình khi gửi riêng:
1. Gửi ảnh sản phẩm gốc (có thể kèm chú thích kích cỡ).
2. Gửi mô tả kích cỡ / kịch bản đầu vào (nếu muốn).
3. Gửi video AI -> Bot tự cắt frame (Contact Sheet) + trả báo cáo chi tiết lỗi kích cỡ & lỗi chính sách TikTok.

## 4. Đối chiếu theo mã SKU

Cần Python 3.11, FFmpeg và FFprobe trong PATH. Chạy từ thư mục dự án.
Sao chép `sku.example.json` thành `sku.json`, thay thông số và đường dẫn bằng ảnh thật
của từng phiên bản. Tách mỗi kích cỡ thành một mã riêng. Chụp trọn vật, chừa viền,
dùng nền tương phản và nhiều góc nhìn. Ghi rõ từng chiều, ví dụ
`cao 22 cm, đường kính 7 cm, 500 ml`. Danh mục này do bạn nhập, không đồng bộ TikTok Shop.

```powershell
python cli_review.py --video "video.mp4" --sku B01
```

Trên Telegram, đặt ALLOWED_TELEGRAM_USER_IDS trong .env để giới hạn truy cập
danh mục, rồi gửi /sku B01 và video. Khi nạp mã thành công bot thay phiên cũ.
Nếu nhập thủ công, gửi /new, ảnh, /sku B01 cao 22 cm, 500 ml rồi gửi video.
Gửi /status để xem thông tin đang dùng.

## 5. Đọc kết quả

Gemini nhận ảnh mẫu, video và các ảnh lấy mẫu để nhận diện sản phẩm, đọc chữ,
trích thoại và chọn góc tương ứng. OpenCV GrabCut tách nền và đo cạnh dài / cạnh ngắn
của hình chữ nhật xoay bao quanh vật. Mức lệch bằng (tỷ lệ video / tỷ lệ mẫu − 1) × 100%.
So sánh thêm với lần đo trước dùng cùng ảnh mẫu. Ngưỡng RATIO_THRESHOLD_PCT=15 là
giá trị khởi đầu để rà soát, không phải ngưỡng của TikTok. Đường viền đỏ đánh dấu
cảnh cần xem lại. Kiểm tra xem viền có bám đúng vật không. Khi không đo được,
xem lại góc chụp, vật che khuất, độ tương phản và khoảng trống quanh sản phẩm.

Kết quả trong data/cli_jobs hoặc data/telegram_jobs gồm report.json, contact_sheet.jpg
và compare_*.jpg cho các cặp đo được. Telegram gửi tối đa ba ảnh ưu tiên cảnh báo.
MAX_FRAMES_EXTRACT mặc định là 8. Tăng số mẫu có thể bắt thêm cảnh ngắn và tăng phí API.
Đối chiếu số hỗ trợ mm/cm/m với tên chiều, ml/l/lít và g/kg. Kiểm tra lại câu
so sánh, số có dấu phân cách hàng nghìn và thông số của vật khác vì có thể báo nhầm.
Ảnh không cho biết số cm thực tế hoặc sự phóng to đồng đều khi thiếu mốc chuẩn.
Kết quả chỉ hỗ trợ rà soát trước khi đăng.

## 6. Tách nền SAM 2 và so sánh DINOv2 tùy chọn

Chạy `python -m pip install -r requirements-vision.txt`, đặt ADVANCED_VISION=1
trong .env rồi khởi động lại. Lần đo đầu cần mạng để tải facebook/sam2.1-hiera-tiny
và facebook/dinov2-small từ Hugging Face. Dùng CUDA khi khả dụng, nếu không dùng CPU.
SAM 2 tách từng ảnh theo vùng Gemini chỉ ra. DINOv2 tính độ tương đồng cosine giữa
hai phần ảnh đã tách. Xem dino_cosine trong JSON, không diễn giải thành xác suất vi phạm.
Đặt ADVANCED_VISION=0 để dùng GrabCut. Cả hai chế độ đều cần GEMINI_API_KEY.
