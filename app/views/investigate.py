import streamlit as st

from components.data import cases, local_runs_for, local_store, recorded, sandbox_status, settings
from components.run_view import render_run
from components.theme import badge, callout, esc

s = settings()
all_cases = cases()
ids = [c["case_id"] for c in all_cases]
by_id = {c["case_id"]: c for c in all_cases}

st.markdown("## 🔎 Issue Investigation")
st.caption("Pick an issue, then inspect what RepoPilot retrieved, the patch it proposed, the tests it ran and the full trace.")

default = st.session_state.get("case_id", "IK-004")
c1, c2 = st.columns([2.2, 1.3], gap="large")
with c1:
    case_id = st.selectbox(
        "Issue", ids, index=ids.index(default) if default in ids else 0,
        format_func=lambda i: f"{i} · {by_id[i]['title']}  [{'held-out' if by_id[i]['split'] == 'test' else 'development'} · {by_id[i]['repository']}]")
    st.session_state["case_id"] = case_id

rec_runs = recorded()
store = local_store()
sources = []
for cfg, label in (("repopilot", "Recorded · RepoPilot (symbol-aware retrieval)"),
                   ("baseline", "Recorded · Baseline (keyword retrieval)")):
    if f"{case_id}__{cfg}" in rec_runs:
        sources.append(("rec", cfg, label))
for row in local_runs_for(case_id)[:5]:
    sources.append(("local", row["run_id"], f"Local · {row['created_at'][:19].replace('T', ' ')} · {row['retriever']}"))

with c2:
    choice = st.selectbox("Run to display", range(len(sources)), format_func=lambda k: sources[k][2]) if sources else None

if not s.is_public:
    sb = sandbox_status()
    with st.expander("Run this issue now (local mode)", expanded=not sources):
        cc = st.columns([1.3, 1.3, 1])
        retr = cc[0].selectbox("Retriever", ["repopilot_symbol_aware", "keyword_baseline"])
        cc[1].selectbox("Patch strategy", ["template_search"], help="The LLM agent appears when a model provider is configured "
                        "(REPOPILOT_PROVIDER). None is configured, so only the deterministic strategy is offered.")
        disabled = not sb.get("available")
        if disabled:
            st.warning(f"Sandbox unavailable: {sb.get('reason')}. Untrusted tests are never run on the host.")
        if cc[2].button("Run in sandbox", type="primary", disabled=disabled, width="stretch"):
            from repopilot.service import run_case
            with st.status("Running pipeline in the sandbox…", expanded=True) as status:
                st.write("Ingest → worktree → index → retrieve → reproduce → patch → validate → test")
                try:
                    rec = run_case(case_id, "template_search", retr, s, store)
                    status.update(label=f"Finished: {rec['outcome']}", state="complete")
                    st.session_state["show_run"] = rec["run_id"]
                except Exception as exc:  # noqa: BLE001 - shown as a friendly message, not a stack trace
                    status.update(label="Run failed", state="error")
                    st.error(f"The run could not complete: {type(exc).__name__}: {str(exc)[:300]}")
            st.rerun()
else:
    callout("<b>Public demo:</b> execution is disabled. You are looking at recorded runs that were executed locally in "
            "the Docker sandbox. Clone the repository to run RepoPilot yourself.", "info")

rec = None
pinned = st.session_state.pop("show_run", None)
if pinned and store is not None:
    rec = store.get(pinned)
elif choice is not None:
    kind, key, _ = sources[choice]
    rec = rec_runs[f"{case_id}__{key}"] if kind == "rec" else store.get(key)

st.divider()
if rec is None:
    c = by_id[case_id]
    st.markdown(f"### {esc(case_id)} · {esc(c['title'])}")
    st.markdown(c["body"])
    st.info("No run is available for this issue yet." + ("" if s.is_public else " Use “Run this issue now” above."))
else:
    st.markdown(f"### {esc(case_id)} · {esc(rec['issue']['title'])}")
    render_run(rec, store if not rec.get("recorded") else None)
