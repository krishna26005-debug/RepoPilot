"""Unified diff parsing, generation and application.

Standard library only: this module is also copied into the sandbox image and
used by the in-container harness, so it must not import anything from RepoPilot.

Application is strict: every context and removed line must match exactly (after
normalising line endings). A hunk may be found at an offset of up to
MAX_OFFSET lines from its stated position, like `patch` with fuzz 0.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

MAX_OFFSET = 50
_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


class PatchFormatError(ValueError):
    """The patch text is not a well-formed unified diff."""


class PatchApplyError(ValueError):
    """The patch does not apply to the current file contents."""


@dataclass
class Hunk:
    old_start: int
    old_len: int
    new_start: int
    new_len: int
    lines: List[Tuple[str, str]] = field(default_factory=list)  # (tag, text) tag in ' ', '-', '+'

    @property
    def old_lines(self) -> List[str]:
        return [t for tag, t in self.lines if tag in (" ", "-")]

    @property
    def new_lines(self) -> List[str]:
        return [t for tag, t in self.lines if tag in (" ", "+")]


@dataclass
class FilePatch:
    old_path: Optional[str]
    new_path: Optional[str]
    hunks: List[Hunk] = field(default_factory=list)
    extended_headers: List[str] = field(default_factory=list)

    @property
    def path(self) -> str:
        return self.new_path or self.old_path or ""

    @property
    def is_new_file(self) -> bool:
        return self.old_path is None

    @property
    def is_deletion(self) -> bool:
        return self.new_path is None

    @property
    def added(self) -> int:
        return sum(1 for h in self.hunks for tag, _ in h.lines if tag == "+")

    @property
    def removed(self) -> int:
        return sum(1 for h in self.hunks for tag, _ in h.lines if tag == "-")


def _strip_prefix(raw: str) -> Optional[str]:
    raw = raw.split("\t", 1)[0].strip()
    if raw == "/dev/null":
        return None
    if raw.startswith("a/") or raw.startswith("b/"):
        raw = raw[2:]
    return raw


def parse_unified_diff(text: str) -> List[FilePatch]:
    """Parse a (git-style or plain) unified diff into FilePatch objects."""
    if not isinstance(text, str) or not text.strip():
        raise PatchFormatError("patch is empty")
    if "GIT binary patch" in text or "Binary files " in text:
        raise PatchFormatError("binary patches are not supported")
    lines = text.replace("\r\n", "\n").split("\n")
    patches: List[FilePatch] = []
    current: Optional[FilePatch] = None
    pending_headers: List[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("diff --git ") or line.startswith("index ") or line.startswith("similarity index") \
                or line.startswith("rename ") or line.startswith("new file mode") or line.startswith("deleted file mode") \
                or line.startswith("old mode") or line.startswith("new mode"):
            pending_headers.append(line)
            i += 1
            continue
        if line.startswith("--- "):
            if i + 1 >= len(lines) or not lines[i + 1].startswith("+++ "):
                raise PatchFormatError(f"line {i + 1}: '---' header without '+++'")
            current = FilePatch(_strip_prefix(line[4:]), _strip_prefix(lines[i + 1][4:]),
                                extended_headers=pending_headers)
            pending_headers = []
            patches.append(current)
            i += 2
            continue
        m = _HUNK_RE.match(line)
        if m:
            if current is None:
                raise PatchFormatError(f"line {i + 1}: hunk before file header")
            old_start, old_len = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
            new_start, new_len = int(m.group(3)), int(m.group(4) if m.group(4) is not None else 1)
            hunk = Hunk(old_start, old_len, new_start, new_len)
            i += 1
            seen_old = seen_new = 0
            while i < len(lines) and (seen_old < old_len or seen_new < new_len):
                hl = lines[i]
                if hl.startswith("\\"):
                    i += 1
                    continue
                tag = hl[:1] if hl else " "
                body = hl[1:] if hl else ""
                if tag not in (" ", "-", "+"):
                    raise PatchFormatError(f"line {i + 1}: unexpected line in hunk: {hl[:40]!r}")
                hunk.lines.append((tag, body))
                if tag in (" ", "-"):
                    seen_old += 1
                if tag in (" ", "+"):
                    seen_new += 1
                i += 1
            if seen_old != old_len or seen_new != new_len:
                raise PatchFormatError(
                    f"hunk @@ -{old_start},{old_len} +{new_start},{new_len} @@ has wrong line counts")
            while i < len(lines) and lines[i].startswith("\\"):
                i += 1
            current.hunks.append(hunk)
            continue
        if line.strip() == "" or current is None:
            i += 1
            continue
        raise PatchFormatError(f"line {i + 1}: unexpected content outside hunk: {line[:40]!r}")
    if not patches:
        raise PatchFormatError("no file headers ('---'/'+++') found")
    for fp in patches:
        if not fp.hunks:
            raise PatchFormatError(f"file {fp.path!r} has no hunks")
        if fp.old_path is None and fp.new_path is None:
            raise PatchFormatError("both paths are /dev/null")
    return patches


def _detect_newline(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def apply_file_patch(original: Optional[str], fp: FilePatch) -> Optional[str]:
    """Apply one FilePatch to file text. Returns the new text (None for a deletion)."""
    if fp.is_new_file:
        if original is not None:
            raise PatchApplyError(f"{fp.path}: file already exists")
        new_lines: List[str] = []
        for h in fp.hunks:
            new_lines.extend(h.new_lines)
        return "\n".join(new_lines) + "\n"
    if original is None:
        raise PatchApplyError(f"{fp.path}: file does not exist")
    nl = _detect_newline(original)
    had_trailing_nl = original.endswith(("\n", "\r\n"))
    src = original.replace("\r\n", "\n").split("\n")
    if had_trailing_nl:
        src = src[:-1]
    out: List[str] = []
    cursor = 0
    for h in fp.hunks:
        old = h.old_lines
        expected = max(h.old_start - 1, 0) if h.old_len else h.old_start
        pos = _find_hunk(src, old, expected, cursor)
        if pos is None:
            raise PatchApplyError(f"{fp.path}: hunk @@ -{h.old_start},{h.old_len} @@ does not match file contents")
        out.extend(src[cursor:pos])
        out.extend(h.new_lines)
        cursor = pos + len(old)
    out.extend(src[cursor:])
    if fp.is_deletion:
        if out:
            raise PatchApplyError(f"{fp.path}: deletion patch leaves content behind")
        return None
    text = nl.join(out)
    if had_trailing_nl or not out:
        text += nl
    return text


def _find_hunk(src: List[str], old: List[str], expected: int, min_pos: int) -> Optional[int]:
    def matches(pos: int) -> bool:
        return pos >= min_pos and pos + len(old) <= len(src) and src[pos:pos + len(old)] == old

    if matches(expected):
        return expected
    for delta in range(1, MAX_OFFSET + 1):
        for pos in (expected - delta, expected + delta):
            if matches(pos):
                return pos
    return None


def make_unified_diff(path: str, old: str, new: str, context: int = 3) -> str:
    """Create a git-style unified diff for one file (LF line endings)."""
    a = old.replace("\r\n", "\n").splitlines()
    b = new.replace("\r\n", "\n").splitlines()
    body = list(difflib.unified_diff(a, b, f"a/{path}", f"b/{path}", lineterm="", n=context))
    if not body:
        return ""
    return f"diff --git a/{path} b/{path}\n" + "\n".join(body) + "\n"
