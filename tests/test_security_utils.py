import pytest

from repopilot.config import get_settings
from repopilot.utils.paths import UnsafePathError, normalize_relpath, safe_join
from repopilot.utils.redact import REDACTED, redact, redact_obj


@pytest.mark.parametrize("bad", ["", "/etc/passwd", "C:/Windows/x.py", "c:x", "a\\b.py", "../x.py", "a/../../x.py",
                                 "a//b.py", ".git/config", "x\x00.py"])
def test_normalize_relpath_rejects_unsafe(bad):
    with pytest.raises(UnsafePathError):
        normalize_relpath(bad)


def test_normalize_relpath_accepts_and_normalizes():
    assert normalize_relpath("./pkg/mod.py") == "pkg/mod.py"
    assert normalize_relpath("pkg/sub/mod.py") == "pkg/sub/mod.py"


def test_safe_join_stays_inside_root(tmp_path):
    assert safe_join(tmp_path, "a/b.py") == (tmp_path / "a" / "b.py").resolve()
    with pytest.raises(UnsafePathError):
        safe_join(tmp_path, "../escape.py")


@pytest.mark.parametrize("secret", [
    "sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123",
    "sk-abcdefghijklmnopqrstuvwx",
    "ghp_abcdefghijklmnopqrstuvwxyz0123456789",
    "AKIAABCDEFGHIJKLMNOP",
    "xoxb-1234567890-abcdefghij",
])
def test_redact_known_token_shapes(secret):
    out = redact(f"before {secret} after")
    assert secret not in out and REDACTED in out


def test_redact_assignments_and_private_keys():
    text = "API_KEY=supersecretvalue\npassword: 'hunter2hunter2'\n-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----"
    out = redact(text)
    assert "supersecretvalue" not in out and "hunter2hunter2" not in out and "MIIabc" not in out


def test_redact_env_secret_values(monkeypatch):
    monkeypatch.setenv("MY_SERVICE_TOKEN", "value-from-environment-123")
    assert "value-from-environment-123" not in redact("leaked value-from-environment-123 here")


def test_redact_obj_recurses():
    obj = {"a": ["token=abcdefghij"], "b": {"c": "sk-ant-api03-zzzzzzzzzzzzzzzz"}, "n": 3}
    out = redact_obj(obj)
    assert "abcdefghij" not in str(out) and "zzzzzzzz" not in str(out) and out["n"] == 3


def test_redact_leaves_normal_text():
    assert redact("assert add(2, 3) == 5") == "assert add(2, 3) == 5"


def test_unknown_mode_fails_closed(monkeypatch):
    monkeypatch.setenv("REPOPILOT_MODE", "production-please")
    assert get_settings().is_public


def test_public_mode_from_env(monkeypatch):
    monkeypatch.setenv("REPOPILOT_MODE", "public")
    assert get_settings().mode == "public"
