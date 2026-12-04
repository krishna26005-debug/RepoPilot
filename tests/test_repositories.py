from dataclasses import replace

import pytest

from repopilot.repositories.ingest import InvalidRepository, inspect_repository
from repopilot.repositories.registry import RepositoryNotApproved, RepositoryUnavailable, resolve_repository
from repopilot.repositories.workspace import WorkspaceError, WorkspaceManager


def test_inspect_excludes_secrets_and_binaries(tiny_repo):
    root, sha = tiny_repo
    snap = inspect_repository(root, sha)
    assert snap.base_commit == sha
    included = {f.path for f in snap.included}
    reasons = {f.path: f.reason for f in snap.excluded}
    assert "calc/ops.py" in included and "tests/test_ops.py" in included
    assert ".env" in reasons and "secret" in reasons[".env"]
    assert "data.bin" in reasons and reasons["data.bin"] == "binary file"


def test_inspect_size_and_file_limits(tiny_repo):
    root, sha = tiny_repo
    snap = inspect_repository(root, sha, max_file_bytes=40)
    big = [f for f in snap.excluded if "larger than" in f.reason]
    assert big, "files over the size limit must be excluded"
    snap2 = inspect_repository(root, sha, max_files=2)
    assert len(snap2.included) == 2
    assert any("file limit" in f.reason for f in snap2.excluded)


def test_inspect_rejects_bad_commit_and_path(tiny_repo, tmp_path):
    root, _ = tiny_repo
    with pytest.raises(InvalidRepository):
        inspect_repository(root, "0" * 40)
    with pytest.raises(InvalidRepository):
        inspect_repository(tmp_path / "missing")


def test_registry_rejects_unapproved_paths(tiny_repo, settings):
    root, _ = tiny_repo
    with pytest.raises(RepositoryNotApproved):
        resolve_repository("not-a-sample", settings)
    with pytest.raises(RepositoryNotApproved):
        resolve_repository(str(root), settings)  # no allowed roots configured


def test_registry_allows_paths_under_allowed_roots(tiny_repo, settings, tmp_path):
    root, _ = tiny_repo
    s = replace(settings, allowed_roots=(tmp_path.resolve(),))
    repo = resolve_repository(str(root), s)
    assert repo.kind == "local" and repo.path == root.resolve()
    (tmp_path / "plain").mkdir()
    with pytest.raises(RepositoryUnavailable):
        resolve_repository(str(tmp_path / "plain"), s)


def test_workspace_isolates_changes_and_cleans_up(tiny_repo, tmp_path):
    root, sha = tiny_repo
    wm = WorkspaceManager(tmp_path / "ws")
    ws = wm.create(root, sha, "run-test-1")
    target = ws.path / "calc" / "ops.py"
    target.write_text(target.read_text().replace("age > 18", "age >= 18"))
    diff = wm.diff(ws)
    assert "-    return age > 18" in diff and "+    return age >= 18" in diff
    assert "age > 18" in (root / "calc" / "ops.py").read_text(), "original checkout must be untouched"
    wm.reset(ws)
    assert wm.diff(ws) == ""
    wm.cleanup(ws)
    assert not ws.path.exists()


def test_workspace_rejects_bad_ids_and_duplicates(tiny_repo, tmp_path):
    root, sha = tiny_repo
    wm = WorkspaceManager(tmp_path / "ws")
    with pytest.raises(WorkspaceError):
        wm.create(root, sha, "../evil")
    ws = wm.create(root, sha, "run-dup")
    with pytest.raises(WorkspaceError):
        wm.create(root, sha, "run-dup")
    wm.cleanup(ws)


def test_workspace_cannot_live_inside_repo(tiny_repo):
    root, sha = tiny_repo
    with pytest.raises(WorkspaceError):
        WorkspaceManager(root / "inner").create(root, sha, "run-inside")
