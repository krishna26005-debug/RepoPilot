import streamlit as st

from components.data import cases, results, settings
from components.theme import SERIES, badge, card, chips, esc, kpi, section

res = results()
s = settings()

st.markdown("""
<div class="rp-hero">
  <div class="rp-eyebrow">AI developer tool · repository investigation · patch review</div>
  <h1>RepoPilot</h1>
  <p>Give it a Python repository and a bug report. RepoPilot indexes the code with the AST, retrieves the files and
  functions that matter (and says <i>why</i>), reproduces the bug in an isolated container, proposes a minimal patch,
  validates it, re-runs the tests, records every step in a trace — and then <b>stops for a human</b>. It never merges.</p>
</div>""", unsafe_allow_html=True)

mode_badges = [
    badge("info", "Public demo · recorded runs" if s.is_public else "Local mode · execution enabled"),
    badge("neutral", "Offline · deterministic repair (no LLM)", "⚙"),
    badge("good", "Tests run in Docker · network off · non-root", "🛡"),
    badge("warning", "Synthetic benchmark (16 cases)", "ⓘ"),
]
st.markdown(f'<div class="rp-mode">{"".join(mode_badges)}</div>', unsafe_allow_html=True)

if res:
    t = res["repair"]["repopilot"]["by_split"]["test"]
    tb = res["repair"]["baseline"]["by_split"]["test"]
    rr = res["retrieval"]["repopilot_symbol_aware"]["by_split"]["test"]
    rb = res["retrieval"]["keyword_baseline"]["by_split"]["test"]
    oc = res.get("oracle_check", {})
    src = f"reports/results/{res['experiment_id']}.json"
    section("Measured on the held-out split")
    c = st.columns(4)
    h = t["hidden_validation_pass"]
    c[0].markdown(kpi("Hidden tests passed", f"{h['num']}/{h['den']}", "held-out bug cases whose patch passed tests the "
                      f"system never saw · baseline {tb['hidden_validation_pass']['num']}/{tb['hidden_validation_pass']['den']}", src),
                  unsafe_allow_html=True)
    c[1].markdown(kpi("Retrieval MRR", f"{rr['mrr']:.3f}", f"symbol-aware vs <b>{rb['mrr']:.3f}</b> keyword baseline "
                      f"· gold file(s) in top-3: {rr['all_gold_in_top3']['num']}/{rr['all_gold_in_top3']['den']} vs "
                      f"{rb['all_gold_in_top3']['num']}/{rb['all_gold_in_top3']['den']}", src), unsafe_allow_html=True)
    c[2].markdown(kpi("Clarification", f"{t['correct_clarifications']['num']}/{t['correct_clarifications']['den']}",
                      "ambiguous issue correctly sent back for clarification instead of patched", src),
                  unsafe_allow_html=True)
    c[3].markdown(kpi("Benchmark sanity", f"{oc.get('ok_count', '–')}/{len(oc.get('cases', [])) or '–'}",
                      "cases where the reference fix passes and hidden tests fail on the buggy base", src),
                  unsafe_allow_html=True)
    st.markdown("<div class='rp-kpi-note'></div>", unsafe_allow_html=True)
    st.caption("Passing tests is evidence about those tests, not proof of correctness. Both configurations use the same "
               "deterministic repair engine; the held-out improvement is in retrieval, not in fixes. See Benchmark Results.")

section("Try a sample issue")
featured = [("IK-004", "Boundary bug · patch found", "good"), ("TB-005", "Ambiguous · asks to clarify", "warning"),
            ("IK-005", "Multi-file · no patch (honest failure)", "serious")]
by_id = {c["case_id"]: c for c in cases()}
cols = st.columns(3)
for col, (cid, label, role) in zip(cols, featured):
    c = by_id[cid]
    with col:
        st.markdown(card(f"{cid} · {c['title']}", f"{badge(role, label)}<p style='margin-top:10px'>"
                         f"{esc(c['body'][:170])}…</p>{chips([c['repository'], 'held-out' if c['split'] == 'test' else 'dev'])}"),
                    unsafe_allow_html=True)
        if st.button(f"Open {cid}", key=f"open-{cid}", width="stretch"):
            st.session_state["case_id"] = cid
            st.switch_page("pages/investigate.py")

section("How a run works")
steps = [("Ingest", "base commit + exclusions", "det"), ("Workspace", "git worktree", "det"),
         ("Index", "AST + FTS5", "det"), ("Retrieve", "ranked, with reasons", "det"),
         ("Reproduce", "must FAIL first", "det"), ("Patch", "search or LLM", "mix"),
         ("Validate", "paths · size · tests", "det"), ("Test", "repro + regression", "det"),
         ("Review", "human decides", "human")]
html = ['<div class="rp-steps">']
for i, (t, d, kind) in enumerate(steps, 1):
    cls = {"det": "good", "mix": "wait", "human": "warn"}[kind]
    tag = {"det": "deterministic", "mix": "strategy", "human": "human"}[kind]
    html.append(f'<div class="rp-step {cls}"><div class="n">{i:02d} · {tag}</div><div class="t">{t}</div>'
                f'<div class="s" style="font-family:Inter">{d}</div></div>')
html.append("</div>")
st.markdown("".join(html), unsafe_allow_html=True)
st.caption("Green = deterministic code · dashed blue = pluggable patch strategy (no model is configured in this demo) · "
           "amber = human decision.")

section("Safety boundaries")
b = st.columns(3)
b[0].markdown(card("Untrusted code never runs on the host",
                   "<ul><li>Tests run in a fresh Docker container per job</li><li><code>--network none</code>, uid 10001, "
                   "read-only root, all capabilities dropped</li><li>Memory, CPU, PID and time limits; no host mounts, "
                   "no Docker socket, no env vars</li></ul>"), unsafe_allow_html=True)
b[1].markdown(card("Only allow-listed actions",
                   "<ul><li>Only <code>python -m pytest &lt;validated targets&gt;</code> can execute</li><li>Patches: no path "
                   "traversal, no test/CI/config edits, ≤3 files, ≤80 lines</li><li>Repository text is treated as data, "
                   "never as instructions</li></ul>"), unsafe_allow_html=True)
b[2].markdown(card("Humans decide",
                   "<ul><li>Patches live only in a disposable worktree</li><li>No merge, push or pull request — ever</li>"
                   "<li>Public demo is read-only: recorded runs, no execution, no paid model calls</li></ul>"),
              unsafe_allow_html=True)
