"""Visual system for the RepoPilot dashboard: CSS, colour roles and small HTML components.

Colour roles follow the validated reference palette (dark mode): series slot 1 blue
and slot 2 orange; status colours are reserved for state and always ship with an
icon + label.
"""

from __future__ import annotations

import html
from typing import Iterable, List, Optional

import streamlit as st

# ---- colour roles (dark mode, validated reference palette) -------------------
SURFACE = "#191919"
BG = "#0f1115"
TEXT = "#efefef"
TEXT_2 = "#9c9c9c"
GRID = "#2a2a2a"
SERIES = {"repopilot": "#338ced", "baseline": "#e76624"}
STATUS = {"good": "#0aac23", "warning": "#fbb315", "serious": "#f18a59", "critical": "#dc3c3d", "neutral": "#8a8f98",
          "info": "#338ced"}

OUTCOME_STYLE = {
    # outcome -> (status role, icon, label)
    "patch_ready_for_review": ("good", "✓", "Patch ready for review"),
    "needs_clarification": ("warning", "?", "Needs clarification"),
    "no_patch_found": ("serious", "∅", "No patch found"),
    "could_not_reproduce": ("warning", "≠", "Could not reproduce"),
    "patch_invalid": ("critical", "✕", "Patch rejected by validation"),
    "patch_failed_tests": ("critical", "✕", "Patch failed tests"),
    "environment_error": ("critical", "!", "Environment error"),
    "error": ("critical", "!", "Pipeline error"),
}
TEST_STYLE = {
    "passed": ("good", "✓", "Passed"), "failed": ("critical", "✕", "Failed"),
    "timed_out": ("serious", "⏱", "Timed out"), "no_tests_collected": ("warning", "∅", "No tests collected"),
    "error": ("critical", "!", "Could not run"), "environment_error": ("critical", "!", "Environment error"),
    "not_run": ("neutral", "–", "Not run"),
}
CATEGORY_STYLE = {
    "passed_hidden_validation": ("good", "✓", "Passed hidden validation"),
    "correct_clarification": ("good", "?", "Correctly asked to clarify"),
    "overfit_to_reproduction": ("serious", "≈", "Overfit to reproduction"),
    "no_candidate_passed": ("serious", "∅", "No candidate passed"),
    "relevant_file_not_retrieved": ("critical", "⌕", "Relevant file not retrieved"),
    "unwarranted_patch": ("critical", "!", "Patched an ambiguous issue"),
}

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');
:root {{ --rp-bg:{BG}; --rp-surface:{SURFACE}; --rp-surface-2:#202227; --rp-border:#2c2f36; --rp-text:{TEXT};
        --rp-text-2:{TEXT_2}; --rp-accent:{SERIES['repopilot']}; --rp-good:{STATUS['good']};
        --rp-warn:{STATUS['warning']}; --rp-serious:{STATUS['serious']}; --rp-crit:{STATUS['critical']}; }}
html, body, [class*="css"], .stApp {{ font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif; }}
.stApp {{ background: radial-gradient(1200px 600px at 85% -10%, rgba(51,140,237,0.10), transparent 60%), var(--rp-bg); }}
.block-container {{ padding-top: 2.2rem; padding-bottom: 4rem; max-width: 1320px; }}
h1, h2, h3, h4 {{ letter-spacing: -0.01em; }}
code, pre, .rp-mono, .rp-diff, .rp-chip, .rp-ev .d, .rp-ev .m, .rp-step .s, .rp-kpi .src {{
  font-family: 'JetBrains Mono', ui-monospace, Consolas, monospace !important;
  font-variant-ligatures: none !important; font-feature-settings: "liga" 0, "calt" 0 !important; }}
[data-testid="stSidebar"] {{ background: #121418; border-right: 1px solid var(--rp-border); }}
[data-testid="stHeader"] {{ background: transparent; }}
#MainMenu, footer {{ visibility: hidden; }}

/* hero */
.rp-hero {{ padding: 28px 32px; border: 1px solid var(--rp-border); border-radius: 18px;
  background: linear-gradient(135deg, rgba(51,140,237,0.14), rgba(25,25,25,0.6) 55%), var(--rp-surface); margin-bottom: 18px; }}
.rp-eyebrow {{ color: var(--rp-accent); font-weight: 600; font-size: 0.78rem; letter-spacing: .12em; text-transform: uppercase; }}
.rp-hero h1 {{ font-size: 2.35rem; margin: 6px 0 8px 0; font-weight: 700; color: var(--rp-text); }}
.rp-hero p {{ color: #c9cbd1; font-size: 1.02rem; max-width: 860px; line-height: 1.55; margin: 0; }}

/* cards */
.rp-card {{ background: var(--rp-surface); border: 1px solid var(--rp-border); border-radius: 14px; padding: 18px 20px; height: 100%; }}
.rp-card h4 {{ margin: 0 0 6px 0; font-size: 0.98rem; color: var(--rp-text); font-weight: 600; }}
.rp-card p, .rp-card li {{ color: #c3c6cc; font-size: 0.9rem; line-height: 1.5; }}
.rp-muted {{ color: var(--rp-text-2); font-size: 0.85rem; }}
.rp-section {{ font-size: 1.15rem; font-weight: 600; margin: 26px 0 10px 0; color: var(--rp-text); display:flex; align-items:center; gap:10px; }}
.rp-section .rp-rule {{ flex:1; height:1px; background: var(--rp-border); }}

/* KPI tiles */
.rp-kpi {{ background: var(--rp-surface); border: 1px solid var(--rp-border); border-radius: 14px; padding: 16px 18px; height: 100%; }}
.rp-kpi .label {{ color: var(--rp-text-2); font-size: 0.78rem; text-transform: uppercase; letter-spacing: .07em; font-weight: 600; }}
.rp-kpi .value {{ color: var(--rp-text); font-size: 2.0rem; font-weight: 700; margin-top: 4px; line-height: 1.1; }}
.rp-kpi .value small {{ font-size: 1.0rem; color: var(--rp-text-2); font-weight: 500; }}
.rp-kpi .sub {{ color: #b3b6bd; font-size: 0.82rem; margin-top: 6px; line-height: 1.4; }}
.rp-kpi .src {{ color: #6f737b; font-size: 0.72rem; margin-top: 8px; font-family: 'JetBrains Mono', monospace; }}

/* badges & chips */
.rp-badge {{ display:inline-flex; align-items:center; gap:6px; padding: 3px 10px; border-radius: 999px; font-size: 0.78rem;
  font-weight: 600; border: 1px solid; white-space: nowrap; }}
.rp-dot {{ width:8px; height:8px; border-radius:50%; display:inline-block; }}
.rp-chip {{ display:inline-block; padding: 2px 8px; border-radius: 6px; background: var(--rp-surface-2); border: 1px solid var(--rp-border);
  color: #c9cbd1; font-size: 0.76rem; margin: 2px 4px 2px 0; font-family: 'JetBrains Mono', monospace; }}
.rp-mode {{ display:flex; gap:10px; flex-wrap: wrap; align-items:center; margin: 10px 0 0 0; }}

/* pipeline stepper */
.rp-steps {{ display:flex; gap:6px; flex-wrap: wrap; margin: 6px 0 4px 0; }}
.rp-step {{ flex: 1 1 0; min-width: 0; background: var(--rp-surface); border: 1px solid var(--rp-border); border-radius: 10px;
  padding: 9px 10px; position: relative; }}
.rp-step .n {{ font-size: 0.68rem; color: var(--rp-text-2); font-weight: 600; letter-spacing: .06em; text-transform: uppercase; }}
.rp-step .t {{ font-size: 0.84rem; font-weight: 600; color: var(--rp-text); margin-top: 2px; }}
.rp-step .s {{ font-size: 0.72rem; margin-top: 3px; color: var(--rp-text-2); font-family: 'JetBrains Mono', monospace; }}
.rp-step.good {{ border-top: 3px solid var(--rp-good); }}
.rp-step.crit {{ border-top: 3px solid var(--rp-crit); }}
.rp-step.warn {{ border-top: 3px solid var(--rp-warn); }}
.rp-step.serious {{ border-top: 3px solid var(--rp-serious); }}
.rp-step.skip {{ border-top: 3px solid #3a3d44; opacity: .55; }}
.rp-step.wait {{ border-top: 3px dashed var(--rp-accent); }}

.rp-steps {{ flex-wrap: nowrap; }}
@media (max-width: 1000px) {{ .rp-steps {{ flex-wrap: wrap; }} .rp-step {{ flex: 1 1 18%; }} }}
@media (max-width: 640px) {{ .rp-step {{ flex: 1 1 30%; }} }}
.rp-step .n {{ white-space: nowrap; overflow: hidden; text-overflow: ellipsis; font-size: 0.64rem; letter-spacing: .04em; }}
.rp-table td.id, .rp-table td.nw {{ white-space: nowrap; }}
.rp-kpi-note {{ margin-top: 10px; }}

/* diff */
.rp-diff {{ background: #111317; border: 1px solid var(--rp-border); border-radius: 12px; overflow: auto; font-size: 0.82rem; }}
.rp-diff table {{ border-collapse: collapse; width: 100%; font-family: 'JetBrains Mono', monospace; }}
.rp-diff td {{ padding: 1px 10px; white-space: pre; vertical-align: top; border: none; }}
.rp-diff td.ln {{ color: #5c6068; text-align: right; user-select: none; width: 1%; border-right: 1px solid #23262c; }}
.rp-diff tr.add td.code {{ background: rgba(10,172,35,0.16); color: #c8f5cf; }}
.rp-diff tr.add td.ln {{ background: rgba(10,172,35,0.10); }}
.rp-diff tr.del td.code {{ background: rgba(220,60,61,0.17); color: #ffd0d0; }}
.rp-diff tr.del td.ln {{ background: rgba(220,60,61,0.10); }}
.rp-diff tr.hunk td {{ background: rgba(51,140,237,0.10); color: #8fbff5; }}
.rp-diff tr.file td {{ background: #1b1e24; color: var(--rp-text); font-weight: 600; padding: 7px 10px; }}
.rp-diff td.code {{ color: #d4d6db; }}

/* timeline */
.rp-tl {{ border-left: 2px solid var(--rp-border); margin-left: 8px; padding-left: 16px; }}
.rp-ev {{ position: relative; padding: 6px 0 8px 0; }}
.rp-ev::before {{ content: ""; position: absolute; left: -23px; top: 11px; width: 10px; height: 10px; border-radius: 50%;
  background: var(--c, #3a3d44); border: 2px solid var(--rp-bg); }}
.rp-ev .h {{ font-size: 0.85rem; color: var(--rp-text); font-weight: 600; }}
.rp-ev .m {{ font-size: 0.75rem; color: var(--rp-text-2); font-family: 'JetBrains Mono', monospace; }}
.rp-ev .d {{ font-size: 0.78rem; color: #b8bbc2; font-family: 'JetBrains Mono', monospace; margin-top: 2px; white-space: pre-wrap; word-break: break-word; }}

/* tables */
.rp-table {{ width:100%; border-collapse: separate; border-spacing: 0; font-size: 0.86rem; }}
.rp-table th {{ text-align:left; color: var(--rp-text-2); font-weight:600; font-size: 0.74rem; text-transform: uppercase; letter-spacing: .06em;
  padding: 8px 10px; border-bottom: 1px solid var(--rp-border); }}
.rp-table td {{ padding: 9px 10px; border-bottom: 1px solid #23262c; color: #d6d8dc; vertical-align: top; }}
.rp-table tr:hover td {{ background: rgba(255,255,255,0.02); }}

/* file ranking */
.rp-rank {{ display:flex; gap:12px; align-items:flex-start; padding: 10px 0; border-bottom: 1px solid #23262c; }}
.rp-rank .r {{ min-width: 30px; height: 30px; border-radius: 8px; background: var(--rp-surface-2); border: 1px solid var(--rp-border);
  display:flex; align-items:center; justify-content:center; font-weight:700; color: var(--rp-text); font-size: 0.85rem; }}
.rp-rank .p {{ font-family: 'JetBrains Mono', monospace; font-size: 0.88rem; color: var(--rp-text); }}
.rp-rank .why {{ font-size: 0.8rem; color: #aeb2b9; margin-top: 3px; }}
.rp-bar {{ height: 6px; border-radius: 4px; background: #24272d; margin-top: 7px; overflow: hidden; }}
.rp-bar > span {{ display:block; height:100%; border-radius: 4px; background: var(--rp-accent); }}

/* callouts */
.rp-callout {{ border: 1px solid var(--rp-border); border-left: 4px solid var(--c, var(--rp-accent)); border-radius: 10px;
  padding: 12px 16px; background: var(--rp-surface); color: #d3d5da; font-size: 0.9rem; line-height: 1.5; margin: 8px 0; }}
.rp-callout b {{ color: var(--rp-text); }}

/* streamlit widgets */
div[data-testid="stTabs"] button[role="tab"] {{ font-weight: 600; }}
div[data-testid="stExpander"] {{ border: 1px solid var(--rp-border); border-radius: 12px; background: var(--rp-surface); }}
div[data-testid="stMetric"] {{ background: var(--rp-surface); border: 1px solid var(--rp-border); border-radius: 12px; padding: 12px 14px; }}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def esc(x) -> str:
    return html.escape(str(x), quote=True)


def badge(role: str, label: str, icon: str = "") -> str:
    c = STATUS.get(role, STATUS["neutral"])
    return (f'<span class="rp-badge" style="color:{TEXT};border-color:{c}55;background:{c}1f">'
            f'<span class="rp-dot" style="background:{c}"></span>{esc(icon)} {esc(label)}</span>')


def outcome_badge(outcome: Optional[str]) -> str:
    role, icon, label = OUTCOME_STYLE.get(outcome or "", ("neutral", "…", outcome or "unknown"))
    return badge(role, label, icon)


def test_badge(status: str) -> str:
    role, icon, label = TEST_STYLE.get(status, ("neutral", "–", status))
    return badge(role, label, icon)


def category_badge(cat: str) -> str:
    role, icon, label = CATEGORY_STYLE.get(cat, ("neutral", "–", cat.replace("_", " ")))
    return badge(role, label, icon)


def chips(items: Iterable[str]) -> str:
    # escape markdown emphasis characters too: st.markdown would otherwise italicise globs like **/test_*.py
    return "".join(f'<span class="rp-chip">{esc(i).replace("*", "&#42;").replace("_", "&#95;")}</span>' for i in items)


def section(title: str) -> None:
    st.markdown(f'<div class="rp-section">{esc(title)}<span class="rp-rule"></span></div>', unsafe_allow_html=True)


def kpi(label: str, value: str, sub: str = "", src: str = "", unit: str = "") -> str:
    unit_html = f" <small>{esc(unit)}</small>" if unit else ""
    src_html = f'<div class="src">source: {esc(src)}</div>' if src else ""
    return (f'<div class="rp-kpi"><div class="label">{esc(label)}</div><div class="value">{esc(value)}{unit_html}</div>'
            f'<div class="sub">{sub}</div>{src_html}</div>')


def callout(body_html: str, role: str = "info") -> None:
    st.markdown(f'<div class="rp-callout" style="--c:{STATUS.get(role, STATUS["info"])}">{body_html}</div>',
                unsafe_allow_html=True)


def card(title: str, body_html: str) -> str:
    return f'<div class="rp-card"><h4>{esc(title)}</h4>{body_html}</div>'


def render_diff(diff: str) -> str:
    """Side-numbered unified diff as HTML (all content escaped)."""
    if not diff.strip():
        return '<div class="rp-muted">No diff.</div>'
    rows: List[str] = []
    old_n = new_n = 0
    for line in diff.splitlines():
        if line.startswith("diff --git") or line.startswith("index "):
            continue
        if line.startswith("--- "):
            continue
        if line.startswith("+++ "):
            rows.append(f'<tr class="file"><td colspan="3">📄 {esc(line[4:].removeprefix("b/"))}</td></tr>')
            continue
        if line.startswith("@@"):
            try:
                parts = line.split(" ")
                old_n = int(parts[1].split(",")[0][1:])
                new_n = int(parts[2].split(",")[0][1:])
            except (IndexError, ValueError):
                pass
            rows.append(f'<tr class="hunk"><td class="ln"></td><td class="ln"></td><td class="code">{esc(line)}</td></tr>')
            continue
        if line.startswith("+"):
            rows.append(f'<tr class="add"><td class="ln"></td><td class="ln">{new_n}</td><td class="code">+ {esc(line[1:])}</td></tr>')
            new_n += 1
        elif line.startswith("-"):
            rows.append(f'<tr class="del"><td class="ln">{old_n}</td><td class="ln"></td><td class="code">- {esc(line[1:])}</td></tr>')
            old_n += 1
        elif line.startswith("\\"):
            continue
        else:
            rows.append(f'<tr><td class="ln">{old_n}</td><td class="ln">{new_n}</td><td class="code">  {esc(line[1:] if line else "")}</td></tr>')
            old_n += 1
            new_n += 1
    return f'<div class="rp-diff"><table>{"".join(rows)}</table></div>'


def plotly_layout(fig, height: int = 320, legend: bool = True):
    fig.update_layout(
        height=height, margin=dict(l=8, r=16, t=36, b=8), paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        font=dict(family="Inter, system-ui, sans-serif", color=TEXT, size=13),
        hoverlabel=dict(bgcolor="#24272d", bordercolor="#3a3d44", font=dict(color=TEXT, family="Inter")),
        showlegend=legend, legend=dict(orientation="h", y=1.12, x=0, font=dict(color=TEXT_2, size=12), bgcolor="rgba(0,0,0,0)"),
        bargap=0.35, bargroupgap=0.12,
    )
    fig.update_xaxes(gridcolor=GRID, zerolinecolor="#3a3d44", linecolor="#3a3d44", tickfont=dict(color=TEXT_2))
    fig.update_yaxes(gridcolor=GRID, zerolinecolor="#3a3d44", linecolor="#3a3d44", tickfont=dict(color=TEXT_2))
    return fig


def html_table(headers, rows, mono_first: bool = True) -> str:
    """Escaped HTML table in the dashboard style (cells are plain text)."""
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = []
    for r in rows:
        cells = []
        for i, v in enumerate(r):
            cls = "rp-mono id" if (i == 0 and mono_first) else ""
            cells.append(f"<td class='{cls}'>{esc(v)}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    return f"<table class='rp-table'><tr>{head}</tr>{''.join(body)}</table>"
