import pytest

from payguard.main import app, screening_register
from payguard.screening import read_register


@pytest.fixture
def snapshot_screening(monkeypatch):
    """Isolate rule tests from any mutable application workspace."""
    monkeypatch.setitem(app.dependency_overrides, screening_register, read_register)
