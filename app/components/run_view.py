"""Render one RepoPilot run record: issue, context, patch, tests, trace and review."""

from __future__ import annotations

import json
import re
from typing import Dict, List, Optional

import plotly.graph_objects as go
import streamlit as st

from .theme import (SERIES, STATUS, badge, callout, chips, esc, outcome_badge, plotly_layout, render_diff, section,
                    test_badge, category_badge)

PIPELINE = [
    ("ingest", "Ingest", "commit"), ("create_workspace", "Workspace", "worktree"),
    ("index", "Index", "AST"), ("retrieve", "Retrieve", "ranking"), ("plan", "Plan", "template"),
    ("reproduce", "Reproduce", "sandbox"), ("propose_patch", "Patch", "strategy"),
    ("validate_patch", "Validate", "policy"), ("run_tests_after_patch", "Test", "sandbox"), ("review", "Review", "human"),
]


def _step_states(rec: dict) -> Dict[str, dict]:
    states: Dict[str, dict] = {}
    for ev in rec.get("trace", []):
        if ev["kind"] == "step_finished":
            states[ev["step"]] = {"status": ev["data"].get("status"), "dur": ev["data"].get("duration_s")}
        elif ev["kind"] == "plan":
            states["plan"] = {"status": "ok", "dur": None}
    return states


def stepper(rec: dict) -> None:
    states = _step_states(rec)
    outcome = rec.get("outcome")
    html = ['<div class="rp-steps">']
    for i, (key, title, sub) in enumerate(PIPELINE, 1):
        s = states.get(key)
        detail = "skipped"
        cls = "skip"
        if s:
            cls = "good" if s["status"] == "ok" else "crit"
            detail = f"{s['dur'] * 1000:.0f} ms" if s.get("dur") is not None and s["dur"] < 1 else (
                f"{s['dur']:.1f} s" if s.get("dur") is not None else "done")
        if key == "propose_patch" and s and outcome in ("no_patch_found", "needs_clarification"):
            cls, detail = ("serious" if outcome == "no_patch_found" else "warn"), outcome.replace("_", " ")
        if key == "run_tests_after_patch" and s:
            after = {t["command_id"]: t["status"] for t in rec.get("tests_after", [])}
            cls = "good" if after and all(v == "passed" for v in after.values()) else "crit"
        if key == "reproduce" and s:
            r0 = (rec.get("reproduction") or [{}])[0].get("status")
            detail = f"repro {r0}" if r0 else detail
            cls = "good" if r0 == "failed" else ("warn" if r0 == "passed" else cls)
        if key == "review":
            rs = rec.get("review", {}).get("status", "not_requested")
            cls, detail = {"pending": ("wait", "awaiting human"), "accepted": ("good", "accepted"),
                           "rejected": ("crit", "rejected"), "changes_requested": ("warn", "changes requested")
                           }.get(rs, ("skip", "not requested"))
        html.append(f'<div class="rp-step {cls}"><div class="n">{esc(sub)}</div>'
                    f'<div class="t">{esc(title)}</div><div class="s">{esc(detail)}</div></div>')
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)
    st.caption("Top border: green = completed as expected · amber/orange = stopped by design (clarification / no patch) "
               "· red = failure · dashed blue = waiting for a human · grey = not reached. "
               "For *Reproduce*, green means the reproduction test **failed** on the buggy base, as it should.")


def header(rec: dict) -> None:
    exec_label = "Recorded run" if rec.get("recorded") else "Local run"
    exec_role = "info" if rec.get("recorded") else "good"
    mode = "Offline · deterministic (no LLM)" if rec["execution_mode"] == "offline_deterministic" else "Live model"
    repo = rec.get("repository", {})
    b = [outcome_badge(rec.get("outcome")), badge(exec_role, exec_label), badge("neutral", mode, "⚙")]
    st.markdown(f'<div class="rp-mode">{"".join(b)}</div>', unsafe_allow_html=True)
    meta = [f"run {rec['run_id']}", f"{repo.get('name', '?')} @ {str(repo.get('base_commit', ''))[:10]}",
            f"strategy: {rec['strategy']['name']}", f"retriever: {rec['retriever']}",
            f"total {rec.get('timings', {}).get('total_s', '?')} s"]
    st.markdown(f'<div style="margin-top:8px">{chips(meta)}</div>', unsafe_allow_html=True)
    if rec.get("recorded"):
        rf = rec.get("recorded_from", {})
        st.caption(f"Recorded on {rec['created_at'][:19].replace('T', ' ')} UTC from experiment "
                   f"`{rf.get('experiment_id')}` (config `{rf.get('config')}`). Executed locally in the Docker "
                   "sandbox; this page replays the stored record and executes nothing.")


# ----------------------------------------------------------------------- tabs
def tab_issue(rec: dict) -> None:
    i = rec["issue"]
    c1, c2 = st.columns([1.25, 1], gap="large")
    with c1:
        section("Issue")
        st.markdown(f"**{i['title']}**")
        st.markdown(i["body"])
        if i.get("reproduction_steps"):
            st.markdown("**Reproduction steps**")
            st.markdown("\n".join(f"{n}. `{s}`" for n, s in enumerate(i["reproduction_steps"], 1)))
        if i.get("expected_behavior"):
            st.markdown(f"**Expected behaviour:** {i['expected_behavior']}")
        if i.get("reproduction_test"):
            with st.expander("Reproduction test supplied with the issue", expanded=False):
                st.code(i["reproduction_test"], language="python")
        else:
            callout("<b>No reproduction test was supplied.</b> Without a failing test RepoPilot cannot validate a fix.",
                    "warning")
    with c2:
        plan = rec.get("plan") or {}
        section("Investigation plan")
        st.caption(f"Generated by: {plan.get('generated_by', 'n/a')}")
        for n, s in enumerate(plan.get("steps", []), 1):
            st.markdown(f"{n}. {s}")
        if plan.get("hypotheses"):
            section("Top hypotheses (from retrieval)")
            rows = "".join(f"<tr><td class='nw'><span class='rp-mono'>{esc(h['symbol'])}</span><br>"
                           f"<span class='rp-mono rp-muted' style='font-size:.78rem'>{esc(h['path'])}:{esc(h['lines'])}</span></td>"
                           f"<td style='word-break:break-word'>{esc(h['why'])}</td></tr>" for h in plan["hypotheses"])
            st.markdown(f"<table class='rp-table'><tr><th>Symbol · location</th><th>Why it ranks here</th></tr>{rows}</table>",
                        unsafe_allow_html=True)
    if rec.get("outcome") == "needs_clarification":
        callout(f"<b>Clarification requested:</b> {esc(rec.get('outcome_detail', ''))}", "warning")


def _code_ticks(escaped: str) -> str:
    """Turn `name` spans (already HTML-escaped) into inline code."""
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)


def _md_safe(text: str) -> str:
    """Escape markdown emphasis characters for widget labels (e.g. __post_init__)."""
    return text.replace("_", "\\_").replace("*", "\\*")


def tab_context(rec: dict) -> None:
    r = rec.get("retrieval") or {}
    idx = rec.get("index") or {}
    repo = rec.get("repository") or {}
    m = st.columns(5)
    m[0].metric("Files indexed", idx.get("files_indexed", "–"))
    m[1].metric("Symbols", idx.get("symbols", "–"))
    m[2].metric("Files excluded", repo.get("files_excluded", "–"))
    m[3].metric("Context size", f"{r.get('context_chars', 0):,} ch")
    m[4].metric("Retrieval time", f"{(r.get('seconds') or 0) * 1000:.1f} ms")
    st.caption(f"≈{r.get('approx_tokens', 0):,} tokens by the {r.get('approx_tokens_method', 'chars/4 heuristic')}. "
               "The keyword baseline has no symbol ranking.")
    c1, c2 = st.columns([1.1, 1], gap="large")
    with c1:
        section("Ranked files")
        files = r.get("files", [])[:6]
        top = max((f["score"] for f in files), default=1) or 1
        html = []
        for f in files:
            reasons = "<br>".join(_code_ticks(esc(x)) for x in f.get("reasons", [])[:3])
            html.append(f'<div class="rp-rank"><div class="r">{f["rank"]}</div><div style="flex:1">'
                        f'<div class="p">{esc(f["path"])} <span class="rp-muted">· score {f["score"]:.2f}</span></div>'
                        f'<div class="why">{reasons}</div><div class="rp-bar"><span style="width:{100 * f["score"] / top:.0f}%">'
                        f'</span></div></div></div>')
        st.markdown("".join(html) or '<div class="rp-muted">No files matched.</div>', unsafe_allow_html=True)
        if r.get("tests"):
            section("Candidate test files")
            st.markdown(chips(t["path"] for t in r["tests"]), unsafe_allow_html=True)
    with c2:
        section("Ranked symbols")
        syms = r.get("symbols", [])[:8]
        if syms:
            rows = "".join(f"<tr><td class='rp-mono'>{esc(s['qualname'])}</td><td class='rp-mono'>{esc(s['path'])}:{s['start_line']}</td>"
                           f"<td>{s['score']:.2f}</td></tr>" for s in syms)
            st.markdown(f"<table class='rp-table'><tr><th>Symbol</th><th>Location</th><th>Score</th></tr>{rows}</table>",
                        unsafe_allow_html=True)
        else:
            st.markdown('<div class="rp-muted">This retriever ranks whole files only.</div>', unsafe_allow_html=True)
        if repo.get("excluded_examples"):
            with st.expander(f"Excluded paths ({repo.get('files_excluded')})"):
                for e in repo["excluded_examples"]:
                    st.markdown(f"`{e['path']}` — {e['reason']}")
    section("Context passed to the patch strategy")
    for snip in r.get("context", [])[:8]:
        with st.expander(_md_safe(f"{snip['path']} · {snip['label']} · lines {snip['start_line']}–{snip['end_line']}")):
            st.code(snip["text"], language="python")


def _tests_block(results: List[dict], title: str) -> None:
    if not results:
        return
    section(title)
    for t in results:
        counts = t.get("counts") or {}
        c = st.container(border=True)
        c.markdown(f"{test_badge(t['status'])} &nbsp; <span class='rp-mono'>{esc(t['command'])}</span> "
                   f"<span class='rp-muted'>· {t.get('kind')} · exit {t.get('exit_code')} · {t.get('duration_s', 0):.2f} s · "
                   f"{counts.get('passed', 0)} passed, {counts.get('failed', 0)} failed, {counts.get('error', 0)} errors</span>",
                   unsafe_allow_html=True)
        if t.get("detail"):
            c.caption(t["detail"])
        tests = t.get("tests") or []
        problems = [x for x in tests if x["outcome"] != "passed"]
        shown = problems if (len(tests) > 6 and problems) else tests
        if len(tests) > 6 and not problems:
            shown = []
            c.caption(f"All {len(tests)} tests passed — list in the raw output below.")
        tests = shown
        if tests:
            rows = "".join(f"<tr><td>{test_badge('passed' if x['outcome'] == 'passed' else 'failed' if x['outcome'] == 'failed' else 'error')}</td>"
                           f"<td class='rp-mono'>{esc(x['classname'])}::{esc(x['name'])}</td><td>{esc(x.get('message', ''))[:160]}</td></tr>"
                           for x in tests[:40])
            c.markdown(f"<table class='rp-table'><tr><th>Result</th><th>Test</th><th>Message</th></tr>{rows}</table>",
                       unsafe_allow_html=True)
        with c.expander("Raw output (secrets redacted)"):
            st.code((t.get("stdout") or "") + ("\n" + t["stderr"] if t.get("stderr") else ""), language="text")


def tab_patch(rec: dict) -> None:
    outcome = rec.get("outcome")
    role = {"patch_ready_for_review": "good", "needs_clarification": "warning", "no_patch_found": "serious"}.get(outcome, "critical")
    callout(f"{outcome_badge(outcome)}<br><br>{esc(rec.get('outcome_detail', ''))}", role)
    meta = (rec.get("proposal") or {}).get("metadata") or {}
    if meta.get("candidates_generated") is not None:
        k = st.columns(4)
        k[0].metric("Candidates generated", meta.get("candidates_generated"))
        k[1].metric("Evaluated in sandbox", meta.get("candidates_evaluated"))
        k[2].metric("Functions considered", meta.get("functions_considered"))
        k[3].metric("Search time", f"{meta.get('search_seconds', 0):.1f} s")
    patch = rec.get("patch") or {}
    if patch.get("diff"):
        section("Proposed patch (applied only inside the isolated workspace)")
        st.markdown(render_diff(patch["diff"]), unsafe_allow_html=True)
        v = patch.get("validation") or {}
        ok = bool(v.get("ok"))
        vbadge = badge("good" if ok else "critical", "Validation passed" if ok else "Validation failed", "✓" if ok else "✕")
        facts = ["files: " + ", ".join(patch.get("files", [])),
                 "+{} / -{} lines".format(patch.get("added", 0), patch.get("removed", 0)),
                 "base " + str(patch.get("base_commit", ""))[:10], "not merged"]
        st.markdown(f'<div style="margin-top:10px">{vbadge} {chips(facts)}</div>', unsafe_allow_html=True)
        if (rec.get("proposal") or {}).get("rationale"):
            st.markdown(f"**Rationale:** {rec['proposal']['rationale']}")
    elif patch.get("attempts"):
        section("Rejected patch attempts")
        for a in patch["attempts"]:
            st.markdown(render_diff(a["diff"]), unsafe_allow_html=True)
            st.caption("; ".join(a["validation"].get("errors", [])))
    _tests_block(rec.get("reproduction", []), "Before patch — reproduction must fail")
    _tests_block(rec.get("tests_after", []), "After patch — reproduction and regression in the sandbox")
    rf = rec.get("recorded_from") or {}
    if rf.get("hidden_validation") or rf.get("evaluation_category"):
        section("Evaluator view (hidden tests — never shown to the system)")
        st.markdown(f"{category_badge(rf.get('evaluation_category', ''))} &nbsp; hidden validation: "
                    f"{test_badge(rf['hidden_validation']) if rf.get('hidden_validation') else badge('neutral', 'not run (no patch)', '–')}",
                    unsafe_allow_html=True)
    sb = rec.get("sandbox") or {}
    if sb.get("runtime") == "docker":
        with st.expander("Sandbox isolation settings used for these tests"):
            st.markdown(chips(f"{k}: {v}" for k, v in sb.items()), unsafe_allow_html=True)


def tab_trace(rec: dict) -> None:
    trace = rec.get("trace", [])
    starts = {}
    bars = []
    for ev in trace:
        if ev["kind"] == "step_started":
            starts[ev["step"]] = ev["t_ms"]
        elif ev["kind"] == "step_finished" and ev["step"] in starts:
            bars.append((ev["step"], starts[ev["step"]], ev["t_ms"] - starts[ev["step"]]))
    if bars:
        section("Step waterfall")
        fig = go.Figure(go.Bar(
            y=[b[0] for b in bars], x=[max(b[2], 1) for b in bars], base=[b[1] for b in bars], orientation="h",
            marker=dict(color=SERIES["repopilot"], cornerradius=4, line=dict(width=0)),
            hovertemplate="<b>%{y}</b><br>start %{base:.0f} ms<br>duration %{x:.0f} ms<extra></extra>"))
        plotly_layout(fig, height=60 + 34 * len(bars), legend=False)
        fig.update_yaxes(autorange="reversed", showgrid=False)
        fig.update_xaxes(title=dict(text="milliseconds since run start", font=dict(color="#9c9c9c", size=12)))
        st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
    section("Event timeline")
    kinds = sorted({e["kind"] for e in trace})
    default = [k for k in kinds if k not in ("step_started",)]
    chosen = st.multiselect("Event kinds", kinds, default=default, key=f"kinds-{rec['run_id']}")
    colors = {"error": STATUS["critical"], "state_change": SERIES["repopilot"], "tool_call": STATUS["warning"],
              "model_call": "#9887ef", "human_review": STATUS["good"], "step_finished": "#5b6270"}
    html = ['<div class="rp-tl">']
    for ev in trace:
        if ev["kind"] not in chosen:
            continue
        d = ev.get("data") or {}
        if ev["kind"] == "step_finished":
            summ = d.get("summary") or {}
            detail = f"{d.get('status')} · {d.get('duration_s')} s" + (f" · {json.dumps(summ)[:220]}" if summ else "")
        elif ev["kind"] == "state_change":
            detail = f"→ {d.get('status')}" + (f" · {d.get('detail')}" if d.get("detail") else "")
        else:
            detail = json.dumps(d)[:420]
        t = f"+{ev['t_ms']:.0f} ms" if ev.get("t_ms") is not None else ""
        html.append(f'<div class="rp-ev" style="--c:{colors.get(ev["kind"], "#5b6270")}"><div class="h">{esc(ev["step"])} · '
                    f'{esc(ev["kind"])}</div><div class="m">#{ev["seq"]} · {esc(ev["ts"][11:23])} UTC {t}</div>'
                    f'<div class="d">{esc(detail)}</div></div>')
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)
    st.download_button("Download full trace (JSON)", json.dumps(trace, indent=2), file_name=f"{rec['run_id']}-trace.json",
                       mime="application/json", key=f"dl-{rec['run_id']}")


def tab_review(rec: dict, store=None) -> None:
    rv = rec.get("review") or {}
    status = rv.get("status", "not_requested")
    role = {"pending": "info", "accepted": "good", "rejected": "critical", "changes_requested": "warning"}.get(status, "neutral")
    st.markdown(badge(role, f"Review status: {status.replace('_', ' ')}"), unsafe_allow_html=True)
    callout("<b>Human review is the decision point.</b> RepoPilot never merges, pushes or opens pull requests. "
            "A decision here is stored in the local SQLite database and appended to the trace — nothing else happens.",
            "info")
    for h in rv.get("history", []):
        st.markdown(f"- **{h['decision']}** by `{h['reviewer']}` at {h['at']}: {h.get('comment') or '—'}")
    reviewable = status in ("pending", "changes_requested")
    if rec.get("recorded"):
        st.caption("Recorded runs are read-only. Run RepoPilot locally to review your own runs.")
        return
    if store is None or not reviewable:
        if not reviewable:
            st.caption("Only runs that produced a patch awaiting review can be reviewed.")
        return
    with st.form(f"review-{rec['run_id']}"):
        decision = st.radio("Decision", ["accept", "request_changes", "reject"], horizontal=True)
        reviewer = st.text_input("Reviewer", value="local-reviewer", max_chars=80)
        comment = st.text_area("Comment", max_chars=2000)
        if st.form_submit_button("Record decision", type="primary"):
            updated = store.add_review(rec["run_id"], decision, reviewer, comment)
            st.success(f"Recorded locally: {updated['review']['status']}. Nothing was merged.")
            st.rerun()


def render_run(rec: dict, store=None) -> None:
    header(rec)
    st.write("")
    stepper(rec)
    tabs = st.tabs(["Issue & plan", "Code & context", "Patch & tests", "Run trace", "Human review"])
    with tabs[0]:
        tab_issue(rec)
    with tabs[1]:
        tab_context(rec)
    with tabs[2]:
        tab_patch(rec)
    with tabs[3]:
        tab_trace(rec)
    with tabs[4]:
        tab_review(rec, store)
