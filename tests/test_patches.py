import pytest

from repopilot.patches.policy import PatchPolicy, apply_validated_patch, validate_patch
from repopilot.patches.unidiff import (PatchApplyError, PatchFormatError, apply_file_patch, make_unified_diff,
                                       parse_unified_diff)

SRC = "def is_adult(age):\n    return age > 18\n"
FIX = "def is_adult(age):\n    return age >= 18\n"


@pytest.fixture
def ws(tmp_path):
    (tmp_path / "calc").mkdir()
    (tmp_path / "calc" / "ops.py").write_text(SRC, newline="")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_ops.py").write_text("def test_x():\n    assert True\n", newline="")
    (tmp_path / "setup.py").write_text("x = 1\n", newline="")
    return tmp_path


def test_roundtrip_make_and_apply():
    diff = make_unified_diff("calc/ops.py", SRC, FIX)
    fps = parse_unified_diff(diff)
    assert len(fps) == 1 and fps[0].path == "calc/ops.py" and fps[0].added == 1 and fps[0].removed == 1
    assert apply_file_patch(SRC, fps[0]) == FIX


def test_apply_preserves_crlf():
    src = SRC.replace("\n", "\r\n")
    fp = parse_unified_diff(make_unified_diff("calc/ops.py", SRC, FIX))[0]
    assert apply_file_patch(src, fp) == FIX.replace("\n", "\r\n")


def test_apply_fails_on_mismatched_context():
    fp = parse_unified_diff(make_unified_diff("calc/ops.py", SRC, FIX))[0]
    with pytest.raises(PatchApplyError):
        apply_file_patch("def other():\n    pass\n", fp)


def test_parse_rejects_garbage():
    with pytest.raises(PatchFormatError):
        parse_unified_diff("this is not a diff")


def test_valid_patch_applies_only_after_validation(ws):
    v = validate_patch(make_unified_diff("calc/ops.py", SRC, FIX), ws)
    assert v.ok, v.errors
    assert (ws / "calc" / "ops.py").read_text() == SRC, "validation is a dry run"
    assert apply_validated_patch(v, ws) == ["calc/ops.py"]
    assert (ws / "calc" / "ops.py").read_text() == FIX


def test_refuses_to_apply_invalid(ws):
    v = validate_patch("", ws)
    assert not v.ok
    with pytest.raises(PatchApplyError):
        apply_validated_patch(v, ws)


@pytest.mark.parametrize("path", ["tests/test_ops.py", "setup.py"])
def test_protected_files_rejected(ws, path):
    old = (ws / path).read_text()
    v = validate_patch(make_unified_diff(path, old, old + "y = 2\n"), ws)
    assert not v.ok and any("protected" in e for e in v.errors)


def test_traversal_rejected(ws):
    diff = "--- a/../outside.py\n+++ b/../outside.py\n@@ -1 +1 @@\n-a\n+b\n"
    v = validate_patch(diff, ws)
    assert not v.ok and any("rejected path" in e or "invalid patch" in e for e in v.errors)


def test_new_files_and_non_python_rejected(ws):
    new = "--- /dev/null\n+++ b/calc/new.py\n@@ -0,0 +1 @@\n+x = 1\n"
    v = validate_patch(new, ws)
    assert not v.ok and any("new files" in e for e in v.errors)
    (ws / "notes.txt").write_text("a\n", newline="")
    v2 = validate_patch(make_unified_diff("notes.txt", "a\n", "b\n"), ws)
    assert not v2.ok and any("only .py" in e for e in v2.errors)


def test_size_limits(ws):
    big = SRC + "".join(f"x{i} = {i}\n" for i in range(100))
    v = validate_patch(make_unified_diff("calc/ops.py", SRC, big), ws, PatchPolicy(max_changed_lines=80))
    assert not v.ok and any("limit 80" in e for e in v.errors)
    v2 = validate_patch(make_unified_diff("calc/ops.py", SRC, FIX), ws, PatchPolicy(max_bytes=10))
    assert not v2.ok and "bytes" in v2.errors[0]


def test_rename_rejected(ws):
    diff = ("diff --git a/calc/ops.py b/calc/ops2.py\nsimilarity index 90%\nrename from calc/ops.py\n"
            "rename to calc/ops2.py\n--- a/calc/ops.py\n+++ b/calc/ops2.py\n@@ -1,2 +1,2 @@\n def is_adult(age):\n"
            "-    return age > 18\n+    return age >= 18\n")
    v = validate_patch(diff, ws)
    assert not v.ok and any("rename" in e for e in v.errors)
