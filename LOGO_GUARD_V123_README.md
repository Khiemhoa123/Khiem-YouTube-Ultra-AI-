# V12.3 beta — Lọc logo tư liệu video

- Tab 02 BIÊN TẬP → LỌC LOGO TƯ LIỆU VIDEO: mặc định Tắt.
- Chọn Tránh logo mẫu và một ảnh chụp cắt sát logo (PNG/JPG, nền không trong suốt).
- Bộ dò so sánh mẫu hình ảnh ở bốn góc video, lấy mẫu khoảng một khung mỗi giây.
  Nếu thấy logo mẫu hoặc không đọc được cảnh, phần lập timeline thử một đoạn khác
  trong khoảng video chưa sử dụng, rồi thử nguồn khác cùng Number. Không lấy chéo Number.
- Chỉ lọc nguồn video minh họa trong timeline. Ảnh, Interview, voice, nguồn gốc,
  file video, âm thanh, AUTO MEDIA và định dạng xuất CapCut/MP4 không bị thay đổi.
- Không chỉnh sửa, xóa hoặc che watermark. Không xác minh quyền sử dụng tư liệu.
- Mọi lần dò đều theo ảnh mẫu, không nhận diện tùy ý tất cả logo. Có thể bỏ sót
  logo xuất hiện ngắn, logo chuyển động, ở giữa hình, thay đổi tỷ lệ hoặc quá mờ.
  Người dựng cần xem lại timeline và giấy phép, đặc biệt các cảnh phỏng vấn.
- Nếu thiếu cảnh video hợp lệ, trình lập timeline giữ lỗi/cảnh báo tỷ lệ video
  hiện có. Có thể bổ sung tư liệu khác hoặc tắt tính năng cho dự án phù hợp.
- Sử dụng FFmpeg, Pillow, NumPy hiện có; không tải mô hình AI mới.
- Cache timeline bao gồm SHA256 ảnh mẫu khi tính năng bật. Khi tắt, giữ hành vi
  dựng cũ và không dò logo.
- Kiểm thử tự động: mẫu bốn góc, khung sạch, chọn cảnh thay thế, dữ liệu PGM,
  video H.264 tạo bằng FFmpeg, kiểm tra giữ nguyên byte file nguồn và cache ảnh mẫu.
  Cần kiểm tra GUI Windows và CapCut thực tế trước khi phát hành Portable.
