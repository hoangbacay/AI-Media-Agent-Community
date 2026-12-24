# AI Media Agent Community

[English](README.md) · [Video 18 giây](docs/demo.mp4) · [11 lệnh mẫu](docs/RECIPES.md) · [Kiểm thử](docs/VERIFICATION.md) · [Giấy phép MIT](LICENSE)

**Khi người xem rời video, mình đang nói câu gì?** Dùng tệp CSV lưu tỷ lệ giữ chân người xem và phụ đề để tìm đúng đoạn cần xem lại. Bộ công cụ cũng giúp kiểm tra kịch bản, tiêu đề và gợi ý điểm cắt video bằng tiếng Việt hoặc tiếng Anh.

![Trong video giả lập 90 giây, tỷ lệ người xem giảm từ 78% xuống 60% ở giây 40–45.](docs/retention-vi.svg)

## Thử ngay trên máy

Tải và giải nén dự án hoặc dùng Git để sao chép. Mở cửa sổ dòng lệnh tại thư mục chứa tệp này. Cần Python từ 3.11 trở lên. Trên Windows có thể thay `python` bằng `py -3`. Trên macOS và Linux có thể dùng `python3`.

```sh
python scripts/ama.py retention examples/retention.csv --transcript examples/tea.srt --duration 90 --plain
```

[Phụ đề mẫu](examples/tea.srt) kể về cách chụp một ly trà đào. Theo [dữ liệu giả lập](examples/retention.csv), từ giây 40 đến 45, tỷ lệ người xem giảm từ **78% xuống 60%**, tương đương **18 điểm phần trăm**. Lúc đó người dẫn nói câu này.

> Trước khi xem kết quả, mình kể chuyện tìm quán hôm qua nhé.

Thử cho người xem thấy hai bức ảnh trước rồi mới kể chuyện tìm quán. Biểu đồ giúp khoanh vùng đoạn cần xem lại. Muốn biết việc đổi thứ tự có hiệu quả hay không, hãy so sánh với bản dựng mới.

Ba lệnh sau tạo biểu đồ, gợi ý đoạn ngắn và chia chương cho cùng video.

```sh
python scripts/chart.py examples/retention.csv bieu-do.svg --duration 90 --lang vi
python scripts/ama.py shorts examples/tea.srt --count 3 --plain
python scripts/ama.py chapters examples/tea.srt --duration 90 --count 4 --plain
```

Hãy đặt tên mới cho biểu đồ để tránh ghi đè. Lệnh phân tích mặc định trả về JSON. Thêm `--plain` để đọc dạng văn bản hoặc `--help` để xem tùy chọn. [Xem cách chuẩn bị dữ liệu của bạn](docs/RECIPES.md).

Ở cả đoạn tăng và giảm có mốc giây, `said` hiển thị phụ đề giao với đoạn đó. `caption_coverage_pct` cho biết bao nhiêu phần trăm thời gian có phụ đề, chỉ tính một lần nếu các dòng chồng nhau. Tỷ lệ thấp có thể do khoảng lặng hoặc thiếu phụ đề. Xem `caption_gaps` để tìm mốc bắt đầu và kết thúc từng khoảng không có phụ đề, tính bằng giây.

Nếu mọi dòng liên quan đều có mốc từng từ, `timed_words` liệt kê các từ giao với khoảng đang xét và giữ nguyên thời gian gốc. Danh sách rỗng nghĩa là không có từ nào giao với khoảng này.

## Dùng 11 kỹ năng với trợ lý AI

| Công việc | Tên kỹ năng |
| --- | --- |
| Lập kế hoạch, viết kịch bản, kiểm tra tiêu đề và ảnh bìa | `media-plan`, `media-script`, `media-package` |
| Gợi ý cắt video, chia chương và chọn đoạn ngắn | `media-edit`, `media-chapters`, `media-shorts` |
| Kiểm tra mô tả và phân loại bình luận | `media-seo`, `media-comment` |
| Phân tích giữ chân người xem, video nổi bật và tổng quan kênh | `media-retention`, `media-viral`, `media-audit` |

### Claude Code

Để thử trong một phiên, chạy `claude --plugin-dir .` từ thư mục vừa giải nén. Để cài dùng lâu dài, giữ nguyên vị trí thư mục và chạy hai lệnh sau tại đó.

```sh
claude plugin marketplace add ./
claude plugin install ai-media-agent@ai-media-community
```

Mở phiên Claude Code mới và thử nhập yêu cầu sau.

> /ai-media-agent:media-retention Chạy ví dụ trà đào đi kèm. Trích câu thoại ở đoạn giảm mạnh nhất và gợi ý một cách dựng lại. Trả lời bằng tiếng Việt.

### Codex

```sh
python scripts/export_skills.py codex dist/codex
```

Chép từng thư mục `media-*` cần dùng từ `dist/codex/` vào thư mục `.agents/skills/` của dự án đang làm. Giữ nguyên nội dung từng thư mục vì bên trong có mã Python, dữ liệu mẫu và giấy phép. Mở lại Codex tại dự án đó và thử `$media-retention`. Khi xuất lại, chọn thư mục đích mới để tránh ghi đè.

## Dữ liệu và giới hạn

- Các lệnh Python cơ bản chạy ngoại tuyến, không cần tài khoản, khóa API hay thư viện ngoài. Nếu muốn đo thông số ảnh bìa, cài thêm Pillow và lệnh `ama` trong môi trường ảo bằng `python -m pip install ".[image]"`.
- Claude Code và Codex là tùy chọn riêng, có thể tính phí và chuyển câu hỏi, tệp hoặc kết quả lên dịch vụ AI. Với dữ liệu nhạy cảm, chỉ chạy các lệnh Python trên máy.
- Điểm đánh giá và đề xuất là gợi ý để biên tập viên kiểm tra lại. Công cụ không sửa video, kết nối tài khoản kênh hay tự đăng bình luận.
- Dữ liệu mẫu được tạo để minh họa. Hãy lưu số liệu thật và phụ đề riêng bên ngoài thư mục mã nguồn. [Hướng dẫn bảo mật](SECURITY.md).

## Đóng góp

Nếu công cụ đọc sai dấu tiếng Việt, mốc phụ đề hoặc cột trong CSV, hãy gửi [ví dụ ngắn đã ẩn thông tin riêng](CONTRIBUTING.md) kèm kết quả mong đợi. [Ghi công và thư viện sử dụng](THIRD_PARTY_NOTICES.md).
