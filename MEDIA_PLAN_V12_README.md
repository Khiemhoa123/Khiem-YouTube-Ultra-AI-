# Khiêm YouTube V12.2 – AUTO MEDIA

V12.2 đưa chức năng đã thử trên Windows vào mã nguồn chính. Đợt thực tế Debbie Allen: 32/35 video nguồn tải thành công; 3 nguồn bị YouTube từ chối/yêu cầu xác minh. Mặc định 2 luồng, tìm ảnh và tải nhanh đều tắt. Giữ nguyên thuật toán dựng. Video nguồn có thể chọn 60–120 giây (hoặc dài hơn theo JSON), không buộc cắt 7–8 giây. Chưa coi đây là bản EXE phát hành cho tới khi build và thử Windows thành công.

Tab **06 AUTO MEDIA** nằm trong Khiêm YouTube V12 Stable, không cần mở ứng dụng riêng.
Không đổi thuật toán dựng hay CapCut; chỉ thêm bước chuẩn bị tư liệu và tùy chọn ghim đoạn intro.

## V12.1.3: tải video YouTube theo đoạn (thử nghiệm)
- Chế độ mặc định vẫn tải nguồn đầy đủ rồi cắt chính xác (như V12.1.2 đã được thử trên Windows).
- Bật YouTube: tải riêng đoạn (thử nghiệm) để yt-dlp yêu cầu đúng timecode, ép keyframe tại điểm cắt. Kiểm tra lại thời lượng và nội dung trước khi ghim/sử dụng. Nếu lỗi, bỏ chọn và dùng chế độ cũ; không tự tải lại toàn bộ.
- Dùng lại cache video gốc hoặc đoạn đã tải; chỉ lưu cache sau khi xác minh MP4. Đầu ra cũ hợp lệ được tái sử dụng, không ghi đè. Thử tốc độ trong dự án riêng hoặc clip chưa từng tải.
- Hiện phần trăm/tốc độ/ETA nếu yt-dlp có trả dữ liệu; nguồn tải qua FFmpeg có thể chỉ hiện trạng thái và thời gian đã chạy. Chặn thiếu audio với interview.
- Chỉ tải nguồn có quyền; không thay đổi cơ chế xác nhận.

## Cách chạy

1. Chọn kênh/dự án ở Tab 04 hoặc "Thư mục chung" ở Tab 01.
2. Sau khi ChatGPT cung cấp Media Plan, chọn Tab 06 và file JSON (nếu tên là Media_Plan.json trong dự án, tab tự điền).
3. Chọn "Kiểm tra JSON" để xem bảng Number, số lượng, thư mục đích. Bấm BẮT ĐẦU AUTO MEDIA.
4. Chỉ bật quyền tải nguồn trực tuyến khi bạn đã xác nhận quyền sử dụng. File cụ thể được nhập trực tiếp. Mục tìm theo từ khóa mặc định báo thiếu.
5. Nếu bật "Cho phép tìm thử", ảnh/video tìm được sẽ nằm trong _AUTO_MEDIA_REVIEW, không được bộ dựng đọc. Xem lại, dùng "Duyệt file tìm thử" để nhập những file đúng vào kho chính. Trong cửa sổ chọn file có thể chọn nhiều file cùng thư mục. Lịch sử duyệt có trong AUTO_MEDIA_APPROVED.jsonl; báo cáo nguồn/giấy phép là AUTO_MEDIA_REPORT.csv/json.
6. Quay về Tab 01 để kiểm tra tư liệu và xuất CapCut như cũ. Không chạy export/hàng đợi đồng thời với AUTO MEDIA.

## Tương thích project hiện tại

- 01 - Voice: không sửa.
- 02 - Kich Ban TXT: không sửa.
- 03 - Hinh Anh/<số file Voice> (hoặc ảnh/<số> đối với dự án legacy).
- 04 - Video/<số file Voice> (hoặc video/<số> đối với dự án legacy).
- 05 - Interview/<số> (hoặc vị trí Interview trong dự án được chọn ở Tab 01).
- 06 - Xuat Video: không sửa.

Tái sử dụng thư mục như "02 - Number 1" vì engine V12 đọc số đầu tên thư mục.
Media Plan phải dùng đúng **số đứng đầu file Voice/TXT**, không mặc định Number 1 = 1: ví dụ 01 Opening, 02 Number 1, 03 Number 2.
Interview part 0 dành riêng cho intro gốc; ảnh/video part 0 chỉ hợp lệ nếu có Voice/TXT số 0.
Tab báo thiếu nếu số ảnh/video không khớp Voice/TXT hiện có. Tư liệu chưa duyệt không nằm trong các thư mục ảnh/video chính.

## V12.1.1: an toàn dự án và giới hạn tải

- JSON cần `target_project` trùng tên thư mục dự án (không phân biệt dấu, hoa/thường). Media Plan cũ có `project` là tên dự án hoặc bắt đầu đúng tên dự án vẫn dùng được. Sai tên sẽ bị chặn trước khi ghi file.
- Lỗi HTTP 429 được ghi riêng; không thử lại ngay hoặc đổi ảnh gốc để vượt giới hạn. Nguồn cùng nhóm Wikimedia tạm dừng trong dự án này theo Retry-After (ít nhất 60 giây); chạy lại vẫn giữ thời gian chờ. Nguồn khác tiếp tục. Ưu tiên thumbnail đúng kích thước do nguồn cung cấp.
- Tổng kết hiển thị riêng mới, có sẵn, chờ duyệt, lỗi, giới hạn và thiếu. Không xóa ảnh/video đã nhập nhầm từ phiên bản cũ.

## V12.1.2: nhiều nguồn ảnh

- Tìm tự động bằng Openverse, Internet Archive và Wikimedia; xoay vòng nguồn khi cần nhiều ảnh, không tải dồn từ một kho. Archive chỉ nhận metadata có CC BY, CC BY-SA, CC0 hoặc Public Domain Mark, loại NC/ND/không rõ. Tư liệu tìm thử luôn nằm trong kho chờ duyệt; nhãn giấy phép cần kiểm tra trên trang gốc.
- Chọn một dòng image rồi bấm **Tìm ảnh nhiều nguồn** để mở Google Ảnh, Getty Images, Bing Ảnh, Openverse hoặc Internet Archive theo từ khóa của Number. Mở cả 5 nếu muốn so sánh. Google/Bing/Getty là tìm bằng trình duyệt, không phải tải tự động hoặc gỡ watermark; Getty cần quyền phù hợp. Google Custom Search JSON API đã đóng với khách hàng mới.
- Tải ảnh có quyền từ trang gốc; điền link trang gốc, ghi chú quyền và chọn ảnh đã tải. Nhập đúng thư mục Number sau xác nhận, lưu nhật ký AUTO_MEDIA_MANUAL_SOURCES.jsonl. Không ghi đè ảnh cũ.
- JSON nhận source.kind=media_search (tương thích commons_search). Ảnh direct có thể thêm source.fallback_query: nếu tải nguồn chính lỗi và bật tìm thử, thử kho độc lập theo query và lưu ứng viên chờ duyệt; không gửi lại yêu cầu tới host đang cooldown.
- Video: tìm thử Archive/Wikimedia; clip interview vẫn cần link được chọn và timecode xác minh.

## Media Plan schema 1

- type: image / video / interview; part: số nguyên 0–999; title: tên ngắn.
- source.kind: local (path), direct (url trực tiếp HTTPS), youtube (url HTTPS), commons_search (query và count).
- Với video/interview trực tuyến, bắt buộc timecode start/end xác minh (số giây hoặc HH:MM:SS). Local có thể là clip đã cắt sẵn. Không ghi timecode giả.
- Các trường tùy chọn: source.license, source.license_url, source.attribution.
- source.kind=commons_search không được mặc định nhập vào dự án. Bật tùy chọn tìm thử để tìm ảnh qua Openverse/Wikimedia; video Wikimedia lưu tối đa 8 giây đầu nếu không có timecode, phải duyệt.
- Nếu chưa tìm được link chính xác, không bịa nguồn. Dùng query hoặc ghi rõ mục cần bổ sung.

Ví dụ (đường dẫn chỉ minh họa, phải có file thật):
```json
{
  "schema_version": 1,
  "target_project": "Ten du an",
  "assets": [
    {"part": 0, "type": "interview", "title": "Mở đầu", "source": {"kind": "local", "path": "interview_nguon.mp4"}, "start": "00:05:12", "end": "00:05:42"},
    {"part": 2, "type": "image", "title": "Ảnh nhân vật", "source": {"kind": "local", "path": "anh_da_chon.jpg"}},
    {"part": 2, "type": "video", "title": "Cảnh đã chọn", "source": {"kind": "local", "path": "video_nguon.mp4"}, "start": "00:00:12", "end": "00:00:18"}
  ]
}
```

## Intro đã chọn

Nếu bật "Ghim đúng intro part 0" và có đúng một interview part 0 đã cắt thành công, có video + audio và nằm trong giới hạn hiện tại của Tab 02 (tối đa 30 giây), tạo manifest xác minh bằng SHA256 trong thư mục Interview. Khi bật Interview trong bộ dựng chính, nó sử dụng đúng file/độ dài đã ghim thay vì chạy Whisper để chọn lại intro. Bỏ ghim bằng nút trong tab. Nếu clip bị thay đổi hoặc vượt giới hạn, báo lỗi thay vì âm thầm đổi sang clip khác.
Lưu ý: engine V12 vẫn yêu cầu đủ tư liệu interview khác cho cutaway 2 giây từng Number. Intro ghim không thay thế các clip cutaway, và không thay đổi setting Interview nếu chưa bật.

## Chạy source và đóng gói portable

- Python hiện tại cần Pillow; FFmpeg + FFprobe phải có trong PATH hoặc thư mục tools/ffmpeg (portable đã có công cụ).
- YouTube: ứng dụng source có thể dùng yt-dlp module đã cài hoặc yt-dlp.exe. Bản portable sử dụng executable yt-dlp.exe ở tools hoặc PATH; build_portable.py V12.2 bắt buộc có cả yt-dlp.exe và deno.exe trong tools hoặc PATH, kiểm tra --version rồi đóng gói cùng EXE. Bộ đóng gói update chỉ thêm hai công cụ này, giữ nguyên FFmpeg và models của máy nhận. Không dùng sys.executable -m yt_dlp khi app đang frozen.
- Không vượt hạn chế truy cập, DRM, đăng nhập, paywall. Chỉ tải nội dung được phép sử dụng.
- Mặc định 2 luồng (1/2/4/6 tùy chọn), hai tiến trình mã hóa đồng thời. Network timeout và cache; nguồn YouTube vẫn tải nguồn trước khi cắt.
- Nguồn mở được lọc theo metadata giấy phép; vẫn cần xác minh nội dung và quyền sử dụng/ghi công trước khi duyệt.

## Kiểm thử & giới hạn

Chạy: `python -m unittest discover -s tests -p test_media_plan_v12.py -v`.
19 bài kiểm thử offline/mock xác nhận vị trí thư mục V12 thật, số Voice/TXT, tách kho chờ duyệt, duyệt tay, cắt intro 30s đúng timecode và kiểm tra hash, chặn URL video chưa có timecode. Không tự nhận diện khuôn mặt, không xác minh nội dung cảnh; chất lượng lựa chọn do người lập plan/người duyệt xác nhận. Chưa chạy GUI Windows và chưa build/publish EXE.
