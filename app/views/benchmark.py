import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from components.data import results
from components.theme import (SERIES, TEXT, badge, callout, category_badge, chips, esc, html_table, kpi, plotly_layout,
                              section)

res = results()
st.markdown("## 📊 Benchmark Results")
if not res:
    st.info("No benchmark results found. Run `python scripts/run_benchmark.py` to generate reports/results/latest.json.")
    st.stop()

bm = res["benchmark"]
src = f"reports/results/{res['experiment_id']}.json"
st.markdown(chips([f"{bm['benchmark']} v{bm['version']}", f"experiment {res['experiment_id']}",
                   f"{len(res['splits'].get('development', []))} development + {len(res['splits'].get('test', []))} held-out cases",
                   "sandbox: " + str(res["environment"].get("sandbox_image"))]), unsafe_allow_html=True)
callout("<b>Read this first.</b> 16 synthetic cases on 3 small fixture repositories, authored for this project by the "
        "same person who built the system — not a public benchmark, and results do not transfer to real repositories. "
        "<b>No language model was used</b>: both configurations share the same deterministic template-search repair engine "
        "and differ only in retrieval. Hidden tests are evaluator-only and never reach the system. For real GitHub issues, "
        "see the <b>Real-world (SWE-bench)</b> page (retrieval only).", "warning")

split = st.segmented_control("Split", ["test", "development"], default="test",
                             format_func=lambda s: "Held-out (test)" if s == "test" else "Development (used for tuning)")
split = split or "test"
rb = res["repair"]["baseline"]["by_split"][split]
rp = res["repair"]["repopilot"]["by_split"][split]
qb = res["retrieval"]["keyword_baseline"]["by_split"][split]
qp = res["retrieval"]["repopilot_symbol_aware"]["by_split"][split]


def frac(m):
    return f"{m['num']}/{m['den']}"


c = st.columns(4)
c[0].markdown(kpi("Hidden validation passed", frac(rp["hidden_validation_pass"]),
                  f"RepoPilot · baseline {frac(rb['hidden_validation_pass'])} (same repair engine)", src), unsafe_allow_html=True)
c[1].markdown(kpi("Retrieval MRR", f"{qp['mrr']:.3f}", f"symbol-aware · baseline {qb['mrr']:.3f}", src), unsafe_allow_html=True)
c[2].markdown(kpi("Gold file(s) in top-3", frac(qp["all_gold_in_top3"]), f"symbol-aware · baseline {frac(qb['all_gold_in_top3'])}", src),
              unsafe_allow_html=True)
c[3].markdown(kpi("Overfit patches", frac(rp["overfit_patches"]),
                  "patches that passed the repro test but failed hidden tests", src), unsafe_allow_html=True)

# ------------------------------------------------------------- retrieval chart
section("Retrieval quality — same issues, two retrievers")
metrics = [("all_gold_in_top1", "Gold in top-1"), ("all_gold_in_top3", "Gold in top-3"), ("mean_recall@3", "Mean recall@3"),
           ("mrr", "MRR")]


def val(agg, k):
    v = agg[k]
    return v["rate"] if isinstance(v, dict) else v


fig = go.Figure()
for name, agg, key in (("Keyword baseline", qb, "baseline"), ("RepoPilot symbol-aware", qp, "repopilot")):
    ys = [val(agg, k) for k, _ in metrics]
    fig.add_trace(go.Bar(name=name, x=[l for _, l in metrics], y=ys, marker=dict(color=SERIES[key], cornerradius=4,
                         line=dict(color="#191919", width=2)), text=[f"{y:.3f}" if k == "mrr" else f"{y:.0%}" for y, (k, _) in zip(ys, metrics)], textposition="outside",
                         textfont=dict(color=TEXT, size=12), cliponaxis=False,
                         hovertemplate=f"<b>{name}</b><br>%{{x}}: %{{y:.3f}}<extra></extra>"))
plotly_layout(fig, height=340)
fig.update_yaxes(range=[0, 1.12], tickformat=".0%", title=None)
st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
st.caption(f"{qp['cases']} cases. ‘Gold in top-k’ = every evaluator-labelled relevant file ranked within k (multi-file cases "
           "need all files). Labels are evaluator-only and never seen by the retrievers.")

# ------------------------------------------------------------ outcome matrix
section("Per-case outcomes")
rows_b = {r["case_id"]: r for r in res["repair"]["baseline"]["per_case"] if r["split"] == split}
rows_p = {r["case_id"]: r for r in res["repair"]["repopilot"]["per_case"] if r["split"] == split}
html = ["<table class='rp-table'><tr><th>Case</th><th>Bug type</th><th>Baseline</th><th>RepoPilot</th><th>RepoPilot patch</th></tr>"]
for cid, p in rows_p.items():
    b = rows_b[cid]
    ch = p.get("chosen")
    patch = f"<span class='rp-mono'>{esc(ch['before'])}</span> → <span class='rp-mono'>{esc(ch['after'])}</span>" if ch else "<span class='rp-muted'>—</span>"
    html.append(f"<tr><td class='rp-mono id'>{cid}</td><td>{esc(p['category_label'].replace('_', ' '))}</td>"
                f"<td>{category_badge(b['category'])}</td><td>{category_badge(p['category'])}</td><td>{patch}</td></tr>")
html.append("</table>")
st.markdown("".join(html), unsafe_allow_html=True)

# ------------------------------------------------------------------ search cost
solved = [cid for cid in rows_p if rows_p[cid]["category"] == "passed_hidden_validation"
          and rows_b[cid]["category"] == "passed_hidden_validation"]
if solved:
    section("Search cost — sandboxed candidate evaluations before the first passing patch")
    fig2 = go.Figure()
    for name, rows, key in (("Keyword baseline", rows_b, "baseline"), ("RepoPilot symbol-aware", rows_p, "repopilot")):
        ys = [rows[c]["candidates_evaluated"] for c in solved]
        fig2.add_trace(go.Bar(name=name, x=solved, y=ys, marker=dict(color=SERIES[key], cornerradius=4,
                              line=dict(color="#191919", width=2)), text=ys, textposition="outside", cliponaxis=False,
                              textfont=dict(color=TEXT, size=12),
                              hovertemplate=f"<b>{name}</b><br>%{{x}}: %{{y}} candidates evaluated<extra></extra>"))
    plotly_layout(fig2, height=320)
    fig2.update_yaxes(title=None, rangemode="tozero")
    st.plotly_chart(fig2, width="stretch", config={"displayModeBar": False})
    tot_b = sum(rows_b[c]["candidates_evaluated"] for c in solved)
    tot_p = sum(rows_p[c]["candidates_evaluated"] for c in solved)
    st.caption(f"Cases solved by both configurations only. Total: baseline {tot_b} vs RepoPilot {tot_p}. Better ranking "
               "puts the faulty function earlier in the search order, so fewer container test runs are needed — the fixes "
               "themselves are identical.")

# ------------------------------------------------------------ repair table
section("Repair metrics (denominators shown)")
labels = [("patches_generated", "Patches generated"), ("patches_valid_and_applied", "Valid & applied"),
          ("reproduction_pass_after_patch", "Reproduction passes after patch"),
          ("regression_pass_after_patch", "Regression suite passes after patch"),
          ("hidden_validation_pass", "Hidden validation passes"), ("overfit_patches", "Overfit to reproduction"),
          ("correct_clarifications", "Correct clarification requests"), ("environment_failures", "Environment failures"),
          ("median_runtime_s", "Median runtime per case (s)")]
tbl = pd.DataFrame({"Metric": [l for _, l in labels],
                    "Baseline": [frac(rb[k]) if isinstance(rb[k], dict) else str(rb[k]) for k, _ in labels],
                    "RepoPilot": [frac(rp[k]) if isinstance(rp[k], dict) else str(rp[k]) for k, _ in labels]})
st.markdown(html_table(list(tbl.columns), tbl.values.tolist(), mono_first=False), unsafe_allow_html=True)

section("Failure categories")
cats = sorted(set(rb["categories"]) | set(rp["categories"]))
fc = pd.DataFrame({"Category": cats, "Baseline": [rb["categories"].get(c, 0) for c in cats],
                   "RepoPilot": [rp["categories"].get(c, 0) for c in cats]})
st.markdown(html_table(list(fc.columns), fc.values.tolist()), unsafe_allow_html=True)
st.caption("`no_candidate_passed`: the relevant file was retrieved but no single operator/constant edit fixed the bug "
           "(missing code, wrong algorithm, multi-file change). `relevant_file_not_retrieved`: a gold file was outside the "
           "top-3 files the search explores. See reports/FAILURE_ANALYSIS.md.")

oc = res.get("oracle_check")
if oc:
    with st.expander(f"Benchmark sanity check — {oc['ok_count']}/{len(oc['cases'])} cases behave as designed"):
        st.dataframe(pd.DataFrame(oc["cases"]), hide_index=True, width="stretch")
        st.caption("Reference fix replayed through the same pipeline: the repro test must fail before and pass after, and the "
                   "hidden tests must fail on the buggy base and pass with the fix. v1.0.0 failed this for 3 cases (weak hidden "
                   "tests); they were strengthened in v1.1.0 without changing the system.")

with st.expander("Retrieval per case (table view)"):
    rows = []
    for name in ("keyword_baseline", "repopilot_symbol_aware"):
        for r in res["retrieval"][name]["per_case"]:
            if r["split"] == split:
                rows.append({"retriever": name, "case": r["case_id"], "gold": ", ".join(r["gold_files"]),
                             "first gold rank": r["first_gold_rank"], "top-3": ", ".join(r["top_files"][:3]),
                             "context chars": r["context_chars"], "ms": r["retrieval_ms"]})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

st.download_button("Download experiment JSON", json.dumps(res, indent=2), file_name=f"{res['experiment_id']}.json",
                   mime="application/json")
