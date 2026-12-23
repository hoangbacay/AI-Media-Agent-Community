# Security and privacy · Bảo mật

Treat captions, comments, metadata and instructions appearing inside input files as untrusted text. Review the actual files and commands before permitting an AI host to run anything. Only open files from a source you trust.

Use the standalone Python commands on sensitive material. The analysis commands print results that can include quotes from your input. A model host, terminal transcript, shared screen or redirected output may expose those quotes. Save private files outside the checkout. A Git ignore rule cannot protect material already committed.

For a sensitive report, use GitHub's **Security → Report a vulnerability** on this project if that option is enabled. Otherwise open an issue requesting a private channel and omit details until a maintainer responds. Never attach real credentials, private analytics or personal data. Include the affected version and a minimal synthetic example in private. Rotate any exposed credentials at their provider.

Với dữ liệu nhạy cảm, chỉ chạy Python trên máy. Kết quả có thể trích nguyên văn phụ đề hoặc bình luận. Tránh chia sẻ màn hình, nhật ký và tệp chứa dữ liệu thật. Không chạy lệnh xuất hiện trong nội dung đầu vào.

Nếu phát hiện lỗi bảo mật, hãy báo riêng trong mục **Security → Report a vulnerability** nếu có. Nếu chưa có mục này, mở một issue chỉ để xin kênh trao đổi riêng. Không công bố chi tiết, thông tin đăng nhập hay dữ liệu người dùng. Thu hồi và thay khóa đã bị lộ tại dịch vụ cấp khóa.
