"""Dashboard smoke tests with Streamlit's AppTest, in public (read-only) mode."""

import sys

import pytest

from repopilot.config import PROJECT_ROOT

APP = PROJECT_ROOT / "app"
PAGES = ["overview.py", "investigate.py", "benchmark.py", "real_world.py", "methodology.py"]


@pytest.fixture(autouse=True)
def _public(monkeypatch):
    monkeypatch.setenv("REPOPILOT_MODE", "public")
    monkeypatch.syspath_prepend(str(APP))
    yield
    for name in [m for m in sys.modules if m == "components" or m.startswith("components.")]:
        sys.modules.pop(name, None)


def run_page(page):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(APP / "views" / page), default_timeout=60)
    at.run()
    return at


@pytest.mark.parametrize("page", PAGES)
def test_page_renders_without_exceptions(page):
    at = run_page(page)
    assert not at.exception, [e.message for e in at.exception]


def test_investigation_page_is_read_only_in_public_mode():
    at = run_page("investigate.py")
    text = " ".join(m.value for m in at.markdown)
    assert "Recorded run" in text
    assert not any(b.label.startswith("Run ") for b in at.button), "no execution controls in public mode"


def test_benchmark_page_shows_denominators_and_caveat():
    at = run_page("benchmark.py")
    text = " ".join(m.value for m in at.markdown)
    assert "No language model was used" in text and "4/9" in text


def test_real_world_page_states_scope():
    at = run_page("real_world.py")
    text = " ".join(m.value for m in at.markdown)
    assert "Retrieval only" in text and "No tuning" in text
    assert "SWE-bench_Lite" in text
