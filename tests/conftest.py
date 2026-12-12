import pytest

from bentham.store import Store


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("BENTHAM_HOME", str(tmp_path))
    for k in ("BENTHAM_DB", "BENTHAM_SPOOL", "BENTHAM_AGENTS"):
        monkeypatch.delenv(k, raising=False)
    return tmp_path


@pytest.fixture
async def store(tmp_path):
    s = await Store(tmp_path / "t.db").open()
    yield s
    await s.close()
