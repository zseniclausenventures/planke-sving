import pytest


@pytest.fixture(autouse=True)
def eget_hjem(tmp_path, monkeypatch):
    """Ingen test rører den ekte ~/.planke-sving."""
    hjem = tmp_path / "hjem"
    monkeypatch.setenv("PLANKE_SVING_HJEM", str(hjem))
    return hjem
