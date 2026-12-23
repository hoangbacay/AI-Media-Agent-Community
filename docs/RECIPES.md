# Eleven examples · 11 ví dụ thực hành

[English quick start](../README.md) · [Bắt đầu bằng tiếng Việt](../README.vi.md)

Run these commands at the project root. Add `--plain` to see text. The [example files](../examples/) use invented data for a creator filming a glass of tea. The underlying CLI works without an AI host.

Chạy từng lệnh ở thư mục gốc. Thêm `--plain` để đọc kết quả dạng văn bản. Dữ liệu minh họa được xây dựng cho một kênh giả định hướng dẫn chụp ảnh ly trà.

| Skill | What to review · Nội dung cần xem | Run locally · Lệnh chạy |
| --- | --- | --- |
| media-script | Timing and payoff · Thời lượng và lời hứa mở đầu | `python scripts/ama.py script examples/script.json` |
| media-package | Title and thumbnail text · Tiêu đề và chữ trên ảnh bìa | `python scripts/ama.py package --file examples/titles.tsv` |
| media-edit | Potential cuts · Đoạn có thể cắt | `python scripts/ama.py edit examples/tea.srt --duration 90 --summary` |
| media-comment | Feedback groups · Phân loại bình luận | `python scripts/ama.py comments examples/comments.txt` |
| media-plan | Workload and buffer · Khối lượng công việc và thời gian dự phòng | `python scripts/ama.py plan check examples/plan.json` |
| media-viral | Outliers within one channel · Video nổi bật so với cùng kênh | `python scripts/ama.py viral examples/videos.json` |
| media-retention | Moments of audience loss · Mốc giảm tỷ lệ người xem | `python scripts/ama.py retention examples/retention.csv --transcript examples/tea.srt` |
| media-shorts | Clip candidates · Đoạn phù hợp làm video ngắn | `python scripts/ama.py shorts examples/tea.srt --count 3` |
| media-seo | Search terms and description · Từ khóa và mô tả | `python scripts/ama.py seo examples/seo.json` |
| media-chapters | Chapter boundaries · Mốc chia chương | `python scripts/ama.py chapters examples/tea.srt --duration 90 --count 4` |
| media-audit | Channel patterns · Tổng quan hoạt động kênh | `python scripts/ama.py audit examples/channel.json` |

For opening lines, try `python scripts/ama.py hook examples/openings.txt`. To inspect the available rules, use `python scripts/ama.py patterns`. The command `python scripts/ama.py tools` lists the available tools.

## Bring your own files · Dùng tệp của bạn

1. Make a local copy of the relevant example outside this repository. Keep the field names and replace sample values. Save text in UTF-8. Use one comment per line for a plain text file and a real tab between a title and its thumbnail text.
2. Use matching subtitles and analytics for the **same cut**. Start with SRT or WebVTT. If the subtitles came from an earlier cut, check the time offset first.
3. Use `Seconds,Audience retention (%)` as the CSV header for elapsed seconds and viewer percentages. For example, `40,78` means 78% at second 40. Use `--unit percent --duration 90` if the first column gives percentage progress through a 90-second video. With `--unit ratio`, positions range from 0 to 1. Always supply the real length if known.
4. Pass the new paths as separate arguments, quoting paths that contain spaces. Check assumptions and warnings. Never paste private comments into a public issue.

1. Sao chép tệp mẫu tương ứng ra ngoài thư mục dự án. Giữ tên trường, thay nội dung và lưu UTF-8. Mỗi bình luận đặt trên một dòng. Với TSV, dùng phím Tab để tách tiêu đề và chữ trên ảnh.
2. Dùng phụ đề SRT hoặc WebVTT và số liệu của **cùng một bản dựng**. Nếu khác bản, hãy kiểm tra độ lệch thời gian trước.
3. Với cột đầu tính bằng giây, dùng tiêu đề CSV `Seconds,Audience retention (%)`. Dòng `40,78` nghĩa là giây thứ 40 còn 78% người xem. Nếu cột đầu đo tiến độ từ 0 đến 100, thêm `--unit percent --duration 90` cho video dài 90 giây. Nếu đo từ 0 đến 1, dùng `--unit ratio`. Thay 90 bằng thời lượng thật.
4. Bao đường dẫn có khoảng trắng trong dấu ngoặc kép. Đọc kỹ phần giả định và cảnh báo. Giữ kín dữ liệu cá nhân của người bình luận.

## Follow the example · Đọc kết quả

In JSON, inspect `data.drops[0]` for the largest flagged drop, when present. The example has `start=40`, `end=45`, `drop=18` and `said` contains the café story. A video with no flagged drops can return an empty array.

Trong JSON, phần `data.drops[0]` là đoạn giảm mạnh nhất được đánh dấu nếu có. Với dữ liệu mẫu, kết quả là `start=40`, `end=45`, `drop=18` và `said` chứa câu chuyện tìm quán. Danh sách có thể trống nếu công cụ không phát hiện đoạn giảm mạnh.

To reproduce the chart in the README with a new filename, run the following command.

```sh
python scripts/chart.py examples/retention.csv tea-chart.svg --duration 90 --lang en
```
