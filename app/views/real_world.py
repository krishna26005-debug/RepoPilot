import json
import math

import plotly.graph_objects as go
import streamlit as st

from components.data import swebench_results
from components.theme import SERIES, SURFACE, TEXT, badge, callout, chips, esc, html_table, kpi, plotly_layout, section

res = swebench_results()
st.markdown("## 🌍 Real-world issues: SWE-bench Lite")
if not res:
    st.info("No SWE-bench results found. Run `python scripts/run_swebench_retrieval.py` to generate "
            "reports/results/swebench_latest.json.")
    st.stop()

bm = res["benchmark"]
ds = bm["dataset"]
src = f"reports/results/{res['experiment_id']}.json"
B = res["retrieval"]["keyword_baseline"]
P = res["retrieval"]["repopilot_symbol_aware"]
qb, qp = B["all"], P["all"]
n = bm["cases"]
repos = sorted({r["repo"] for r in P["per_case"]})

st.markdown(chips([f"{ds['name']} @ {ds['revision'][:7]}", f"{n} real GitHub issues", f"{len(repos)} open-source projects",
                   f"experiment {res['experiment_id']}", "retrieval only"]), unsafe_allow_html=True)
callout("<b>What this measures.</b> Real issues from 12 popular Python projects (Django, scikit-learn, sympy, pytest, …), "
        "with the gold file taken from the fix that was actually merged. The retrievers see the issue text only, with no "
        "hints, tests or patch, and must find the file that was changed. <b>Retrieval only:</b> no patches were generated "
        "and no tests were run, because these projects need build environments the offline sandbox does not provide. "
        "<b>No tuning:</b> retriever weights were frozen on the synthetic development split before this track existed. "
        f"The sample is small (n={n}, 3 per project), so differences of one or two cases are noise.", "warning")


def frac(m):
    return f"{m['num']}/{m['den']}"


c = st.columns(4)
c[0].markdown(kpi("Retrieval MRR", f"{qp['mrr']:.3f}", f"symbol-aware · baseline {qb['mrr']:.3f}", src), unsafe_allow_html=True)
c[1].markdown(kpi("Gold file at rank 1", frac(qp["all_gold_in_top1"]), f"symbol-aware · baseline {frac(qb['all_gold_in_top1'])}", src),
              unsafe_allow_html=True)
c[2].markdown(kpi("Gold file in top-3", frac(qp["all_gold_in_top3"]), f"symbol-aware · baseline {frac(qb['all_gold_in_top3'])}", src),
              unsafe_allow_html=True)
sym = qp.get("symbol_hit@5")
c[3].markdown(kpi("Gold function in top-5", frac(sym) if sym else "–",
                  "symbol-aware only (the baseline ranks files, not symbols)", src), unsafe_allow_html=True)

# ------------------------------------------------------------------ overall chart
section("Fault localisation on real issues — same issues, two retrievers")
metrics = [("all_gold_in_top1", "Gold at rank 1"), ("all_gold_in_top3", "Gold in top-3"), ("all_gold_in_top5", "Gold in top-5"),
           ("mrr", "MRR")]


def val(agg, k):
    v = agg[k]
    return v["rate"] if isinstance(v, dict) else v


fig = go.Figure()
for name, agg, key in (("Keyword baseline", qb, "baseline"), ("RepoPilot symbol-aware", qp, "repopilot")):
    ys = [val(agg, k) for k, _ in metrics]
    texts = [f"{y:.3f}" if k == "mrr" else f"{agg[k]['num']}/{agg[k]['den']}" for y, (k, _) in zip(ys, metrics)]
    fig.add_trace(go.Bar(name=name, x=[lbl for _, lbl in metrics], y=ys, text=texts, textposition="outside",
                         marker=dict(color=SERIES[key], cornerradius=4, line=dict(color=SURFACE, width=2)),
                         textfont=dict(color=TEXT, size=12), cliponaxis=False,
                         hovertemplate=f"<b>{name}</b><br>%{{x}}: %{{y:.3f}}<extra></extra>"))
plotly_layout(fig, height=340)
fig.update_yaxes(range=[0, 1.12], tickformat=".0%", title=None)
st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
st.caption(f"{n} instances, one gold file each (SWE-bench Lite only contains single-file fixes). MRR scores an unranked "
           "gold file as 0.")

# ------------------------------------------------------------------ per-case dumbbell
section("Where the fixed file ranked, issue by issue")
rows_b = {r["case_id"]: r for r in B["per_case"]}
rows_p = {r["case_id"]: r for r in P["per_case"]}
ranks = [r["first_gold_rank"] for r in list(rows_b.values()) + list(rows_p.values()) if r["first_gold_rank"]]
cap = 10 ** math.ceil(math.log10(max(ranks + [10]) * 1.5))  # "not ranked" column, beyond every real rank


def plot_rank(r):
    return r["first_gold_rank"] or cap


order = sorted(rows_p, key=lambda cid: (plot_rank(rows_p[cid]), plot_rank(rows_b[cid]), cid), reverse=True)
fig2 = go.Figure()
for cid in order:
    xb, xp = plot_rank(rows_b[cid]), plot_rank(rows_p[cid])
    fig2.add_trace(go.Scatter(x=[xb, xp], y=[cid, cid], mode="lines", line=dict(color="#3a3d44", width=2),
                              hoverinfo="skip", showlegend=False))
for name, rows, key, sym_ in (("Keyword baseline", rows_b, "baseline", "circle"),
                              ("RepoPilot symbol-aware", rows_p, "repopilot", "diamond")):
    fig2.add_trace(go.Scatter(
        x=[plot_rank(rows[c]) for c in order], y=order, mode="markers", name=name,
        marker=dict(color=SERIES[key], size=11, symbol=sym_, line=dict(color=SURFACE, width=2)),
        customdata=[[rows[c]["first_gold_rank"] or "not ranked", rows[c]["gold_files"][0], rows[c]["repo"]] for c in order],
        hovertemplate=f"<b>{name}</b><br>%{{y}} · %{{customdata[2]}}<br>gold: %{{customdata[1]}}"
                      "<br>rank: %{customdata[0]}<extra></extra>"))
plotly_layout(fig2, height=max(420, 22 * len(order) + 90))
ticks = [t for t in (1, 2, 3, 5, 10, 20, 50, 100, 200, 500, 1000) if t < cap] + [cap]
fig2.update_xaxes(type="log", tickvals=ticks, ticktext=[str(t) for t in ticks[:-1]] + ["not ranked"],
                  title=dict(text="rank of the gold file (log scale, 1 = best)", font=dict(size=12)),
                  range=[math.log10(0.8), math.log10(cap * 1.4)])
fig2.update_yaxes(tickfont=dict(family="JetBrains Mono, monospace", size=11), title=None)
fig2.add_vrect(x0=0.8, x1=3.5, fillcolor="#338ced", opacity=0.06, line_width=0)
st.plotly_chart(fig2, width="stretch", config={"displayModeBar": False})
st.caption("Each row is one issue; the connector shows how far the two retrievers disagree. The shaded band is the top-3 "
           "files the repair search explores in the main pipeline. Sorted by RepoPilot rank.")

# ------------------------------------------------------------------ per-repo table
section("By project (3 issues each — read as anecdotes, not rates)")
trows = []
for repo in repos:
    ab, ap = B["by_repo"][repo], P["by_repo"][repo]
    trows.append([repo, f"{ab['mrr']:.3f}", f"{ap['mrr']:.3f}", frac(ab["all_gold_in_top3"]), frac(ap["all_gold_in_top3"]),
                  str(next(r["files_indexed"] for r in P["per_case"] if r["repo"] == repo))])
st.markdown(html_table(["Project", "MRR · baseline", "MRR · RepoPilot", "Top-3 · baseline", "Top-3 · RepoPilot",
                        "Files indexed"], trows), unsafe_allow_html=True)

# ------------------------------------------------------------------ per-case table
section("Per-issue detail")


def rank_badge(rk):
    if not rk:
        return badge("neutral", "unranked")
    return badge("good" if rk <= 3 else ("warning" if rk <= 10 else "serious"), f"#{rk}")


WRAP = "overflow-wrap:anywhere;word-break:break-word"
html = ["<table class='rp-table' style='table-layout:fixed'><colgroup><col style='width:22%'><col style='width:24%'>"
        "<col style='width:11%'><col style='width:11%'><col style='width:32%'></colgroup><tr><th>Issue</th><th>Gold file (from the merged fix)</th><th>Baseline</th>"
        "<th>RepoPilot</th><th>RepoPilot top-3 files</th></tr>"]
for cid in sorted(rows_p):
    p, b = rows_p[cid], rows_b[cid]
    top3 = "<br>".join(f"<span class='rp-mono'>{esc(f)}</span>" for f in p["top_files"][:3])
    html.append(f"<tr><td class='rp-mono' style='{WRAP}'><a href='{esc(p['url'])}' target='_blank' rel='noopener'>{esc(cid)}</a></td>"
                f"<td class='rp-mono' style='{WRAP}'>{esc(p['gold_files'][0])}</td><td>{rank_badge(b['first_gold_rank'])}</td>"
                f"<td>{rank_badge(p['first_gold_rank'])}</td><td style='{WRAP}'>{top3}</td></tr>")
html.append("</table>")
st.markdown("".join(html), unsafe_allow_html=True)
st.caption("Issue links open the upstream pull request that fixed it. Badges: green = top-3, amber = top-10, "
           "orange = ranked lower, grey = unranked (outside the retriever's ranked list).")

with st.expander("How this track was run"):
    st.markdown(
        f"- **Dataset:** `{ds['name']}`, split `{ds['split']}`, revision `{ds['revision']}`, file SHA-256 "
        f"`{ds['sha256'][:16]}…` (verified on download). Issue text is downloaded at run time, not stored in this repo.\n"
        f"- **Sample:** {esc(bm['selection']['rule'])}\n"
        "- **Agent-visible:** `problem_statement` only. Not used: `hints_text`, `test_patch`, `FAIL_TO_PASS`, `PASS_TO_PASS`.\n"
        "- **Gold labels:** the files edited by the upstream fix, and the innermost function/class around its changed lines.\n"
        "- **Repositories:** shallow-fetched at the issue's `base_commit` only (the fix is not in the fetched history). "
        "Fetched code is parsed, never executed.\n"
        f"- **Index limits:** up to {res['index_limits']['max_files']:,} files, files over "
        f"{res['index_limits']['max_file_bytes']:,} bytes skipped (same size cap as the main pipeline).\n"
        f"- **Gold file indexable:** {sum(r['gold_indexed'] for r in P['per_case'])}/{n} instances.")
st.download_button("Download experiment JSON", json.dumps(res, indent=2), file_name=f"{res['experiment_id']}.json",
                   mime="application/json")
