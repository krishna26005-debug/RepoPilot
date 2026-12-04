import streamlit as st

from components.theme import badge, callout, card, chips, section
from repopilot.config import Limits
from repopilot.patches.policy import DEFAULT_PROTECTED
from repopilot.sandbox.docker_runner import DockerSandbox

st.markdown("## 🛡️ Methodology & Security")
st.caption("What is deterministic, what would use a model, where the trust boundaries are, and how results were measured.")

section("Architecture")
flow = [("Issue", "untrusted input"), ("Approved repo", "allow-listed"),
        ("Worktree", "file isolation"), ("Index", "AST + FTS5"),
        ("Retriever", "BM25 + structure"), ("Strategy", "search | LLM"),
        ("Policy", "paths · size"), ("Sandbox", "Docker, no net"),
        ("Trace", "SQLite + JSON"), ("Review", "human only")]
html = ['<div class="rp-steps">']
for i, (t, d) in enumerate(flow, 1):
    cls = "warn" if i in (1, 10) else ("wait" if i == 6 else "good")
    html.append(f'<div class="rp-step {cls}"><div class="n">{i:02d}</div><div class="t">{t}</div>'
                f'<div class="s" style="font-family:Inter">{d}</div></div>')
st.markdown("".join(html) + "</div>", unsafe_allow_html=True)

c = st.columns(2, gap="large")
with c[0]:
    section("Deterministic vs model-backed")
    st.markdown("""
| Component | Uses a model? |
|---|---|
| Ingestion, exclusions, base commit | No |
| AST indexing, test links, FTS5 | No |
| Retrieval (both retrievers) | No |
| Investigation plan | No — fixed template filled from retrieval |
| **Template search repair** (offline) | **No** — mutation search + sandbox tests |
| **LLM agent** (live mode) | **Yes** — single agent, read-only tools, ≤12 calls |
| Patch validation, test execution | No |
| Human review | A person |
""")
    st.caption("No model provider is configured in this deployment, so every patch shown was produced by the "
               "deterministic template search. The LLM agent is implemented and unit-tested with a scripted test double only.")
with c[1]:
    section("Hard limits")
    lim = Limits()
    st.markdown(chips([f"patch ≤ {lim.max_patch_files} files", f"patch ≤ {lim.max_patch_changed_lines} changed lines",
                       f"patch ≤ {lim.max_patch_bytes // 1000} KB", f"≤ {lim.max_search_candidates} search candidates",
                       f"≤ {lim.max_agent_tool_calls} agent tool calls", f"≤ {lim.max_revisions} revision",
                       f"test timeout {lim.test_timeout_s}s", f"search budget {lim.search_budget_s}s",
                       f"context ≤ {lim.context_char_budget:,} chars", f"index ≤ {lim.max_index_files} files"]),
                unsafe_allow_html=True)
    section("Protected from patching")
    st.markdown(chips(DEFAULT_PROTECTED), unsafe_allow_html=True)

section("Sandbox configuration (every test job)")
iso = DockerSandbox().isolation_summary()
st.markdown(chips(f"{k}: {v}" for k, v in iso.items()), unsafe_allow_html=True)
st.code(" ".join(DockerSandbox().docker_args("repopilot-<id>")) + "  < job.json", language="bash", wrap_lines=True)

b = st.columns(3)
b[0].markdown(card("Worktree ≠ sandbox", "<p>A <code>git worktree</code> keeps the original checkout untouched, "
                   "but code in it could still do anything if executed on the host. RepoPilot therefore never executes "
                   "repository code on the host — only inside the container, which receives the workspace as a tar over "
                   "stdin.</p>"), unsafe_allow_html=True)
b[1].markdown(card("Prompt-injection stance", "<p>Repository files, issue text and test output are data. The only "
                   "executable command shape is <code>python -m pytest</code> with validated targets, re-checked inside the "
                   "container. A model can propose a diff, never a command.</p>"), unsafe_allow_html=True)
b[2].markdown(card("Known limits", "<p>Container isolation shares the host kernel; a kernel or Docker escape is out of "
                   "scope. Network is off, so tests needing dependencies cannot run. Redaction is pattern-based and can "
                   "miss secrets. See <code>docs/SECURITY_MODEL.md</code>.</p>"), unsafe_allow_html=True)

section("Evaluation methodology")
st.markdown("""
- **Cases:** 16 synthetic bugs in 3 fixture repos (6 development, 10 held-out). Each case is an orphan commit with the bug
  injected; `git log` reveals nothing.
- **What the system sees:** issue title/body/steps/expected behaviour and a *reproduction test* (like a user-supplied repro).
- **What only the evaluator sees:** relevant-file labels and *hidden validation tests*, run after the run finishes.
- **Tuning:** retrieval weights were tuned on the development split only, then frozen before the held-out split was run.
  Mutation operators were fixed before any run.
- **Sanity check:** the reference fix is replayed through the same pipeline for every case.
- **Honesty rules:** denominators always shown; failed and skipped cases are never dropped; passing tests are described as
  passing those tests, not as “fixed”.
""")
callout("Full details: <code>docs/ARCHITECTURE.md</code>, <code>docs/SECURITY_MODEL.md</code>, "
        "<code>docs/EVALUATION_METHODOLOGY.md</code>, <code>reports/FAILURE_ANALYSIS.md</code>.", "info")
