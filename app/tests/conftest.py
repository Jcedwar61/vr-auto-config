import pytest


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    d = tmp_path / "appdata"
    monkeypatch.setenv("VRAC_DATA_DIR", str(d))
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    return d
