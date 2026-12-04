"""Retrieval types shared by all retrievers."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import List, Optional

STOPWORDS = set("""
a an the and or but if then else when while for to of in on at by with from into onto is are was were be been being
it its this that these those as not no yes do does did done can could should would will shall may might must we our
you your they their them he she his her i me my us than so such very also just only even still got instead
expected actual returns return returned should shouldnt doesnt dont isnt cant please fix bug issue error errors
same like some any all each every other one two three new old use used using call called calls value values
""".split())

_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass
class IssueInput:
    """Everything the system is allowed to know about an issue (no evaluator data)."""

    case_id: str
    title: str
    body: str
    reproduction_steps: List[str] = field(default_factory=list)
    expected_behavior: str = ""
    reproduction_test: Optional[str] = None  # source of a user-supplied reproduction test

    @property
    def prose(self) -> str:
        """Title, body and expected behaviour (not the reproduction steps)."""
        return "\n".join([self.title, self.body, self.expected_behavior])

    @property
    def text(self) -> str:
        return "\n".join([self.title, self.body, *self.reproduction_steps, self.expected_behavior])

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class RankedFile:
    path: str
    score: float
    rank: int = 0
    reasons: List[str] = field(default_factory=list)


@dataclass
class RankedSymbol:
    id: str
    path: str
    qualname: str
    kind: str
    start_line: int
    end_line: int
    score: float
    reasons: List[str] = field(default_factory=list)


@dataclass
class ContextSnippet:
    path: str
    start_line: int
    end_line: int
    label: str
    text: str


@dataclass
class RetrievalResult:
    retriever: str
    files: List[RankedFile]
    symbols: List[RankedSymbol]
    tests: List[RankedFile]
    context: List[ContextSnippet]
    query_terms: List[str]
    seconds: float

    @property
    def context_chars(self) -> int:
        return sum(len(s.text) for s in self.context)

    @property
    def approx_tokens(self) -> int:
        """Rough size estimate: characters / 4. Not a real tokenizer count."""
        return self.context_chars // 4

    def top_paths(self, k: int) -> List[str]:
        return [f.path for f in self.files[:k]]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["context_chars"] = self.context_chars
        d["approx_tokens"] = self.approx_tokens
        d["approx_tokens_method"] = "characters/4 heuristic (no tokenizer)"
        return d


def keyword_terms(text: str) -> List[str]:
    """Lowercased, de-duplicated keyword list (plain words, no identifier splitting)."""
    seen, out = set(), []
    for w in _WORD.findall(text):
        w = w.lower()
        if len(w) < 3 or w in STOPWORDS or w in seen:
            continue
        seen.add(w)
        out.append(w)
    return out


def number_lines(text: str, start: int) -> str:
    return "\n".join(f"{start + i:>4} | {line}" for i, line in enumerate(text.split("\n")))
