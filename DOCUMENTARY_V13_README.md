# Khiêm YouTube V13.0 AI Documentary beta 1

Based on verified V12.3.1 Auto Reframe source. The previous modes stay available.

## Cách sử dụng
1. Chọn dự án trong Tab 01 (voice, TXT, ảnh, video theo từng số thứ tự). Auto Media vẫn là Tab 06.
2. Mở Tab 07 AI Documentary, chọn phong cách Sports, Hollywood, Rock, Country, Soul, Fashion hoặc Classic.
3. Mặc định Full HD 30 FPS; mục tiêu 50% video là ưu tiên mềm, mức tối thiểu mặc định 0 là cảnh báo (không còn chu kỳ 1 video/3 ảnh). Không lấy chéo thư mục.
4. Kiểm tra timeline hoặc xuất Preview60s: preview dựng tối đa 60 giây voice, không có intro; lần đầu vẫn phân tích timeline đầy đủ. Lần sau dùng cache nếu nguyên liệu không đổi.
5. Xuất CapCut hoặc MP4. File và tên project có hậu tố _Documentary; preview có thêm _Preview60s.
6. Có thể bật intro thật trong Tab 01 và chọn thêm intro trong Tab 07. Không bắt buộc chèn interview 2 giây ở đầu mỗi Number trong chế độ mới.
7. Không xóa thư mục _documentary_cards trong thư mục xuất khi dự án CapCut còn dùng: thẻ ảnh là PNG có bố cục hoàn chỉnh. Nguồn ảnh gốc vẫn giữ nguyên và được ghi ở timeline JSON.

## Tính năng beta
- Whisper word timestamps, ngắt cảnh ở câu/dấu nghỉ, giới hạn độ dài để tránh cảnh quá lâu. Fallback TXT có thông báo rõ nếu mô hình không hoạt động.
- Chọn ảnh / video theo ý nghĩa, CLIP và tên tệp như bản cũ, ràng buộc không lặp đoạn nguồn. Không tạo video AI bằng mô hình sinh video.
- Thẻ năm, thứ hạng, số liệu hoặc tên có bằng chứng trong TXT / tên ảnh; không bịa sự kiện. Quy tắc nhận diện đơn giản, không phải LLM hiểu mọi ngữ cảnh. Thẻ chưa nhận diện được dùng bố cục ảnh tư liệu.
- Filmstrip, album, archive, profile, rank, event, stat; ba bố cục ảnh thích ứng; bảy palette. Ảnh giữ nguyên tỉ lệ, zoom nhẹ cho cảnh không chữ; video dùng fit-first Auto Reframe đã có.
- Đồ họa là PNG đã ghép, vẫn chỉnh được thời điểm, thời lượng, vị trí clip trong CapCut; không sửa từng chữ như text layer native. Nên kiểm tra xem ảnh và nội dung thẻ có thực sự khớp trước khi đăng. Mặc định cắt thẳng theo nhịp câu, chưa tự sinh nhạc, chưa nhận diện khuôn mặt, chưa áp dụng AI tăng nét/khử nhiễu.
- Không tìm cách xóa watermark; dùng tư liệu có quyền sử dụng. Nguồn không đủ sẽ có cảnh báo hoặc dừng thay vì tự bịa.
- Kiểm thử Linux bằng tư liệu tổng hợp: 5 tests, có sinh MP4 thật (CPU) và kiểm tra duration/streams. Chưa thử GUI, GPU NVIDIA và CapCut trên Windows.

## V13.0.1 – Smooth MP4 preview
- Chỉ sửa render MP4/Xem thử 60 giây của Tab 07: thay zoompan làm tròn vùng crop bằng phép biến đổi phối cảnh tọa độ số thực, nội suy cubic từng frame ở 30 FPS. Giữ endpoints zoom giống preset 105%, không đổi bố cục hay thuật toán lập timeline.
- CapCut xuất dự án bằng nguyên mã capcut.py đã dùng trong Beta 1. Không thay keyframe native đang chạy tốt.
- Preview/MP4 mới mang hậu tố _LargeFrame_SmoothZoom để đối chiếu với file cũ. Cache timeline vẫn dùng được nếu đầu vào không đổi.
- Kiểm thử nhân tạo kiểm tra dịch chuyển điểm ảnh đều, 90 frame/3 giây, và tạo MP4 có tiếng hình đúng duration. Chưa thử GPU/FFmpeg Windows và video thật của người dùng.

- Vùng ảnh tăng lên 87% chiều cao (filmstrip, trước 68%), 90% (album, trước 78%) và 94% (archive, trước 80%); các tỷ lệ là vùng bố cục trước viền. Ảnh fit đúng tỷ lệ, không bắt ảnh dọc phải kéo dãn thành 16:9. Dải phim mỏng và nền mờ lấp khoảng trống. CapCut mới có hậu tố _LargeFrame; dự án cũ và PNG cũ được giữ. Cache timeline nguyên vẹn; cache thẻ ảnh đổi version.


## V13.1 – Visual Variety
- Kho 20 bố cục ảnh (14 loại chung + 6 loại theo chủ đề), 4 thẻ thông tin khác nhau. Theo một preset, 14 loại chung và một loại chủ đề có thể được lựa chọn, cộng các thẻ phù hợp với kịch bản.
- Ưu tiên ảnh tràn khung không viền; ảnh dọc hoặc gần vuông giữ tỷ lệ thật với nền mềm. Không cắt ảnh nguồn để ép tràn màn hình.
- Lập lịch bố cục sau khi lấy timeline/cache: xét tỷ lệ ảnh, ý định đoạn kể, phong cách, lịch sử toàn dự án, giảm lặp kiểu và nhóm bố cục. Không hai ảnh liên tiếp cùng kiểu; filmstrip không xuất hiện trong năm ảnh kế tiếp; hiển thị cùng tiêu đề tối đa một lần. Thay đổi zoom in/zoom out/cảnh tĩnh có kiểm soát.
- Tab 07 có 3 mức: Cân bằng, Đa dạng tối đa, Tự nhiên / ít khung. Đổi mức không cần phân tích lại CLIP/Whisper nếu nguồn và cấu hình khác giữ nguyên.
- Không sửa thời lượng, các clip video thật hoặc nguồn media khi đổi bố cục. Không tự tìm tải thêm ảnh/video ngoài kho dự án. File/dự án có hậu tố _VisualVariety. CapCut exporter và smooth zoom MP4 như V13.0.1.

## V13.2 Black Guard & Quick Preview
- In documentary mode, the 60-second preview scopes narration and numbered media folders BEFORE script preparation, CLIP, Whisper and shot selection. A partial voice section uses a generated WAV and an estimated TXT prefix if local alignment fails. Preview bypasses the complete timeline cache and uses a separate output/report name.
- For candidate video windows, Black Guard checks decoded frames at low resolution, rejects near-uniform black (at least 97.5% grayscale pixels <=24), inaccessible clips and known video-track overruns. It tries ranked alternative starts and shorter shots, then safe photos in the same numbered section. A neutral availability card permits continued narration when no safe material is available. No new internet download service is connected. Real dark scenes may be conservatively excluded.
- Exact adjacent CapCut voice boundaries prevent rounding gaps in documentary drafts. For a black opening interview visual, CapCut preserves real recorded intro audio and uses a neutral availability card. Ordinary non-documentary selection is unchanged.

## V13.3 Smart Auto Reframe (opt-in)
- Tab 01 → AUTO REFRAME → Căn khung thông minh. Set zoom limit (100–120%). Choose the specific videos you own or have permission to reframe/change edge graphics on, and confirm. This mode uses a separate authorization list from old centered-fit approvals; Tab 07 now preserves the chosen mode and approval list. Required attribution/watermarks must stay visible.
- Turn the standalone LỌC LOGO off if you want unapproved sources retained unchanged. Smart Reframe itself estimates corner overlay bounds on approved shots. It expands the detected fragment, tries the smallest feasible zoom and position, verifies the cropped sample, preserves a central safety zone, and rejects over-limit crops. If no safe crop is found, it tries alternative footage, or retains the approved original as a fallback.
- Optional local OpenCV frontal-face cascade protects detected face regions across sampled times. Without OpenCV, the central safety region is used, with more conservative pan and a 115% zoom cap. This is sampled detection, not a guarantee that all faces or overlays will be detected; static scenes and faint/moving overlays may be missed.
- Native CapCut segment scale/transform settings are stored per shot with the original material and editable position. MP4 preview applies the corresponding crop filter. Black Guard checks the original selected segment and the proposed crop. Uncertain display geometry, interviews, and non-approved footage are not cropped by Smart Reframe. Source files are unchanged. Preview is still scoped to the first 60 seconds.
- Tests include reference-logo and automatically detected synthetic overlays, face-protecting crop geometry (simulated face boxes), original file integrity, a synthetic CapCut draft JSON roundtrip, actual FFmpeg cropped frame and planner/MP4 output. Real Windows CapCut rendering and optional OpenCV detection were not tested on the user's computer.

## V13.4 Video Priority
- Documentary Tab 07 defaults to 60% real video footage by timeline duration, with 30% desired minimum when safely usable material exists. The planner now balances the projected actual video duration and reserves the minimum instead of adding a weak CLIP preference. It attempts to avoid more than three consecutive stills when valid video is available. Set the target to zero for a photo-first edit.
- The planner tries the ranked video pool beyond the old eight-source limit, tests additional positions and alternative unused intervals, then attempts shorter clips if needed. A failed CLIP sample alone does not discard a documentary video: filename/sidecar/numbered-folder context is retained and Black Guard must still pass the chosen window. Explicit logo filtering still applies; turn it off to retain unchanged footage with required marks. Smart Reframe and explicit crop authorization are unchanged.
- Black Guard reuses wholly black windows and cached video stream lengths to limit redundant checks. The original selected interval and any proposed crop must remain safe. No cross-number borrowing, unrelated downloads, overlap with previously used video intervals, or insertion of known black frames merely to reach a target. If usable video is insufficient, report the achieved ratio and continue with the safe image/fallback strategy.
- The log now includes per-section source counts, window attempts, black/decode rejections, logo rejections, useful windows, insufficient-length/already-used attempts, CLIP sample fallbacks and the overall duration ratio. These are attempt counts, not unique rejected file counts. The 60-second preview remains scoped to the first 60 seconds and may need more time than old top-eight screening when the available videos are damaged.

### V13.4 Video Decode Fix & Visual Match diagnostics
- Report from the V13.3 user's Windows preview contained 852 Black Guard decode failures, no CLIP frame-read errors, and 0% footage used in both preview sections despite 17 video files and over 26 minutes of source. The underlying FFmpeg stderr was not recorded, so the precise Windows error remains unconfirmed.
- Black Guard now uses FFmpeg's blackdetect filter with null output and checks decoded frame counts, avoiding the rawvideo pipe/encoder. On failure it retries full-frame grayscale PGM decoding, with old/new FFmpeg passthrough modes. Both methods keep the chosen window boundary and real-black rejection. If both fail the detailed stderr, return code and frame count are reported; repeated source errors are summarized without flooding the log. Unknown frames are not certified clean.
- CLIP samples now stay inside the selected video window rather than rounding back to a different scene; image extraction has PNG/JPEG fallback, logs separate decoding vs inference errors, and CUDA image inference can retry on CPU. Selected documentary scenes record their actual sampled CLIP+context score or explicitly metadata-only matching when a score was not available. This is a relevance score, not biometric identity or a proof of event accuracy. Old CLIP sample cache is invalidated once; the first preview may rebuild only relevant features.
