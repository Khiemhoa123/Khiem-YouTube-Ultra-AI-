# V12.3 beta — Lọc logo tư liệu video

- Tab 02 BIÊN TẬP → LỌC LOGO TƯ LIỆU VIDEO: mặc định Tắt.
- Chọn Tự dò logo góc: không cần chuẩn bị ảnh mẫu. Bộ dò tìm đồ họa có cạnh
  sắc nét cố định qua nhiều khung hình trong vùng góc có nền đang chuyển động.
  Đây là phép lọc ước tính, không phải mô hình nhận diện mọi logo.
- Chọn Tránh logo mẫu (tùy chọn) nếu muốn dò một logo cụ thể bằng ảnh chụp
  cắt sát logo (PNG/JPG, nền không trong suốt). Ô ảnh chỉ hiện ở chế độ này.
- Bộ dò so sánh mẫu hình ảnh ở bốn góc video, lấy mẫu khoảng một khung mỗi giây.
  Nếu thấy logo mẫu hoặc không đọc được cảnh, phần lập timeline thử một đoạn khác
  trong khoảng video chưa sử dụng, rồi thử nguồn khác cùng Number. Không lấy chéo Number.
- Chỉ lọc nguồn video minh họa trong timeline. Ảnh, Interview, voice, nguồn gốc,
  file video, âm thanh, AUTO MEDIA và định dạng xuất CapCut/MP4 không bị thay đổi.
- Không chỉnh sửa, xóa hoặc che watermark. Không xác minh quyền sử dụng tư liệu.
- Tự dò logo có thể bỏ sót góc có cảnh tĩnh, logo mờ, logo chuyển động, logo
  ở giữa hình hoặc logo chỉ xuất hiện ngắn; đồ họa cố định khác cũng có thể bị lọc.
  Đoạn quá ngắn để dò được giữ lại kèm cảnh báo xem lại, không ghi nhận là sạch logo.
  Người dựng cần xem lại timeline và giấy phép, đặc biệt các cảnh phỏng vấn.
- Nếu thiếu cảnh video hợp lệ, trình lập timeline giữ lỗi/cảnh báo tỷ lệ video
  hiện có. Có thể bổ sung tư liệu khác hoặc tắt tính năng cho dự án phù hợp.
- Sử dụng FFmpeg, Pillow, NumPy hiện có; không tải mô hình AI mới.
- Tab 01 Kiểm tra dữ liệu lập timeline, lưu cache gồm chế độ dò và (chỉ với
  chế độ ảnh mẫu) SHA256 ảnh mẫu. CAPCUT/MP4 dùng lại cache khi dữ liệu không đổi.
  Khi tắt, giữ hành vi dựng cũ và không dò logo.
- Kiểm thử tự động: mẫu bốn góc, khung sạch, chọn cảnh thay thế, dữ liệu PGM,
  video H.264 tạo bằng FFmpeg, kiểm tra giữ nguyên byte file nguồn và cache ảnh mẫu.
  Cần kiểm tra GUI Windows và CapCut thực tế trước khi phát hành Portable.
