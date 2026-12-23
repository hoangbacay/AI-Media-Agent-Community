import json
import pytest


@pytest.fixture
def write(tmp_path):
    def _write(name, content, encoding="utf-8"):
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False)
        p.write_bytes(content.encode(encoding))
        return p
    return _write


@pytest.fixture(autouse=True, scope="session")
def _private_home(tmp_path_factory):
    """Tests never touch the owner's real data folder."""
    import os
    os.environ["AMA_HOME"] = str(tmp_path_factory.mktemp("home"))
    yield
