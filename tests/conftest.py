import pytest

from payguard.main import app, screening_backend
from payguard.screening import read_register, screen


@pytest.fixture
def snapshot_screening(monkeypatch):
    """Isolate rule tests from any mutable application workspace."""

    def check(request, method, fields):
        return screen(
            request.text, method, fields, read_register(), sender=request.sender
        )

    monkeypatch.setitem(app.dependency_overrides, screening_backend, lambda: check)
