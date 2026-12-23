# Contributing · Đóng góp

Questions, corrections and small examples are welcome in English or Vietnamese. A useful first contribution is a caption that splits at the wrong word, a CSV column that is interpreted incorrectly or a confusing line in the setup guide.

Có thể viết bằng tiếng Việt hoặc tiếng Anh. Một ví dụ nhỏ về lỗi tách câu, nhận sai cột CSV hoặc hướng dẫn khó hiểu rất hữu ích. Hãy thay tên và số liệu thật bằng dữ liệu giả lập.

## Reproduce a problem

1. Start from an [example](docs/RECIPES.md). Reduce the failure to the smallest invented input you can share.
2. Include the command, Python version, operating system and expected and actual output. For a host issue include the host name and version.
3. Keep analytics, personal names, customer material, access tokens and sensitive files out of reports and patches. Follow [SECURITY.md](SECURITY.md) for sensitive issues.

## Change the code

Use Python 3.11 or newer. Create an isolated environment with `python -m venv .venv`. Activate it with `source .venv/bin/activate` on macOS or Linux or `.venv\Scripts\Activate.ps1` in Windows PowerShell.

```sh
python -m pip install -e ".[dev]"
python -m pytest -q
```

- Make one focused change and include a regression test. Preserve the distinction between measurements, assumptions and proposed edits.
- Keep the core commands usable offline. Avoid side effects in analysis code. Unit tests should use synthetic fixtures and temporary files.
- Update the [English](README.md) and [Vietnamese](README.vi.md) guides when a user-visible command changes. Run the relevant [verification steps](docs/VERIFICATION.md).
- In your pull request explain the use case, the result before and after the change, what you tested and any remaining limits. Only submit material you can distribute under the [MIT License](LICENSE).
