import secrets

import pytest

from src.core.config import settings
from src.core.crypto import SecretsUnavailable, assert_jwt_ready


@pytest.mark.parametrize("value", ["", "x" * 31, "ChangeMe" + "x" * 40])
def test_rejects_unsafe_signing_secret(monkeypatch, value):
    monkeypatch.setattr(settings, "supabase_jwt_secret", value)
    with pytest.raises(SecretsUnavailable):
        assert_jwt_ready()


def test_accepts_generated_signing_secret(monkeypatch):
    monkeypatch.setattr(settings, "supabase_jwt_secret", secrets.token_urlsafe(32))
    assert_jwt_ready()
