"""RepoPilot dashboard entry point:  streamlit run app/app.py"""

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "src", Path(__file__).resolve().parent):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

st.set_page_config(page_title="RepoPilot · Evidence-driven patch review", page_icon="🧭", layout="wide",
                   initial_sidebar_state="auto")

from components.data import sandbox_status, settings  # noqa: E402
from components.theme import badge, inject_css  # noqa: E402
from repopilot.service import provider_status  # noqa: E402

inject_css()

pages = [
    st.Page("views/overview.py", title="Overview", icon="🧭", default=True),
    st.Page("views/investigate.py", title="Issue Investigation", icon="🔎"),
    st.Page("views/benchmark.py", title="Benchmark Results", icon="📊"),
    st.Page("views/real_world.py", title="Real-world (SWE-bench)", icon="🌍"),
    st.Page("views/methodology.py", title="Methodology & Security", icon="🛡️"),
]
nav = st.navigation(pages)

with st.sidebar:
    st.markdown("<div style='font-size:1.35rem;font-weight:700;letter-spacing:-.01em'>🧭 RepoPilot</div>"
                "<div class='rp-muted' style='margin-bottom:14px'>Evidence-driven repository investigation & patch review</div>",
                unsafe_allow_html=True)
    s = settings()
    if s.is_public:
        st.markdown(badge("info", "Public demo · read-only"), unsafe_allow_html=True)
        st.caption("Shows recorded runs that were executed locally in the Docker sandbox. Nothing executes here.")
    else:
        sb = sandbox_status()
        st.markdown(badge("good" if sb.get("available") else "warning",
                          "Local · sandbox ready" if sb.get("available") else "Local · sandbox unavailable"),
                    unsafe_allow_html=True)
        st.caption("Execution allowed on approved sample cases only. "
                   + ("" if sb.get("available") else f"({sb.get('reason')})"))
    ps = provider_status(s)
    st.markdown(badge("neutral", "Model: none (offline)" if not ps.get("configured") else f"Model: {ps.get('model')}", "⚙"),
                unsafe_allow_html=True)
    st.caption("No LLM is used unless a provider is configured. Offline patches come from a deterministic "
               "template search, labelled as such everywhere.")
    st.divider()
    st.caption("Never merges · never pushes · tests run only in an isolated container with network disabled.")

nav.run()
