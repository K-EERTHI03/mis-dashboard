"""
The building blocks of the dashboard page.

Most pieces are small HTML snippets styled by style.css. Rules:
- every value that comes from the output files goes through esc() (html.escape)
  before it is put into HTML, so a strange note can't break the page;
- nothing here calculates an MIS figure: we only show what the files say.
HTML is built on one line per piece (no blank lines or indentation), because
Streamlit's markdown would read indented lines as code.
"""

import html
import os
from functools import lru_cache

import altair as alt
import pandas as pd
import streamlit as st

from formatting import (AXIS_LAKH_CRORE, change_text, initials, month_label,
                        rupees, short_month_label, short_rupees)

INDIGO, ORANGE = "#4F46E5", "#F97316"     # chart colours (checked for colour-blind readers)
MUTED, GRID = "#64748B", "#EEF2F7"

# The KPI cards, in 4 groups of 2:
# (group, key in mis_summary.json, label, Material icon, is a count?, "up is good"?)
KPIS = [
    ("Profit & loss", "revenue", "Revenue", "trending_up", False, True),
    ("Profit & loss", "expenses", "Expenses", "receipt_long", False, False),
    ("Cash", "net_cash_flow", "Net cash flow", "swap_vert", False, True),
    ("Cash", "closing_bank_balance", "Closing balance", "account_balance", False, True),
    ("Working capital", "receivables_outstanding", "Receivables", "call_received", False, False),
    ("Working capital", "payables_outstanding", "Payables", "call_made", False, False),
    ("Reconciliation", "unreconciled_amount", "Unreconciled", "report", False, False),
    ("Reconciliation", "unreconciled_count", "Unreconciled lines", "rule", True, False),
]

# exception type -> (readable name, colour tone, icon)
EXCEPTION_TYPES = {
    "duplicate": ("Duplicate", "bad", "content_copy"),
    "amount_mismatch": ("Amount mismatch", "warn", "difference"),
    "needs_review": ("Needs review", "info", "visibility"),
    "unmatched": ("Unmatched", "grey", "link_off"),
}
MATCH_TONES = {"exact": "good", "fuzzy": "info", "review": "warn"}

# A small logo mark: three stacked bars (the three record systems) in a rounded square.
LOGO_SVG = (
    '<svg width="32" height="32" viewBox="0 0 32 32" aria-hidden="true">'
    '<rect width="32" height="32" rx="8" fill="#4F46E5"/>'
    '<rect x="8" y="9" width="16" height="3" rx="1.5" fill="#fff"/>'
    '<rect x="8" y="14.5" width="11" height="3" rx="1.5" fill="#C7D2FE"/>'
    '<rect x="8" y="20" width="14" height="3" rx="1.5" fill="#fff"/>'
    '</svg>'
)


def esc(text):
    """Make text from a file safe to put inside HTML."""
    return html.escape(str(text))


def icon(name, css_class=""):
    """A Material Symbols icon, e.g. icon('payments')."""
    return '<span class="icon %s">%s</span>' % (css_class, name)


def show(html_text):
    st.markdown(html_text, unsafe_allow_html=True)


STYLE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "style.css")


@lru_cache(maxsize=4)
def _read_style(modified_time):
    """Read style.css. Remembered, so the file is read once; the file's
    modified time is part of the key, so an edited file is read again."""
    with open(STYLE_FILE, encoding="utf-8") as handle:
        return handle.read()


def load_style():
    """Put style.css on the page."""
    show("<style>%s</style>" % _read_style(os.path.getmtime(STYLE_FILE)))


# ================================================================ login page

def login_hero():
    """The left half of the login page: gradient, tagline, 3 features."""
    features = [
        ("hub", "Automated matching", "SAP invoices, Tally vouchers and bank lines linked in passes, surest first."),
        ("error", "Exception tracking", "Duplicates, amount differences and unmatched items, each with a clear note."),
        ("monitoring", "Monthly MIS", "Revenue, cash, working capital and reconciliation, month by month."),
    ]
    rows = "".join('<div class="feature">%s<div><b>%s</b><span class="text">%s</span></div></div>'
                   % (icon(name), title, text) for name, title, text in features)
    show('<div class="hero">'
         '<div class="brand">%s Mini MIS Dashboard</div>'
         '<div><h1>Close the books faster</h1>'
         '<p class="lead">SAP, Tally and bank reconciled automatically.</p>%s</div>'
         '<div class="hero-footer">Built by Keerthika G</div>'
         '</div>' % (LOGO_SVG, rows))


def login_heading():
    show('<div class="login-title">Welcome back</div><div class="login-sub">Sign in to continue</div>')


def error_alert(message):
    show('<div class="alert alert-error">%s%s</div>' % (icon("error"), esc(message)))


def demo_box():
    show('<div class="demo-box">%s Demo access: see README</div>' % icon("info"))


# ================================================================ sidebar

def sidebar_brand():
    show('<div class="side-brand">%s Mini MIS Dashboard</div>' % LOGO_SVG)


def side_section(title):
    show('<div class="side-section">%s</div>' % title)


def user_row(name):
    """The signed-in user: initials in a circle, name, role."""
    show('<div class="user-row"><div class="avatar">%s</div>'
         '<div><div class="user-name">%s</div><div class="user-role">Signed in</div></div></div>'
         % (esc(initials(name)), esc(name)))


# ================================================================ header and KPIs

def page_header(month, folder):
    show('<div class="page-header"><div>'
         '<div class="page-title">Financial overview</div>'
         '<div class="page-meta"><span class="chip">%s%s</span>'
         '<span class="muted" title="%s">Data source: output files</span></div>'
         '</div></div>' % (icon("calendar_month"), month_label(month), esc(os.path.abspath(folder))))


def kpi_card(key, label, icon_name, value, is_count, up_is_good, previous, previous_label):
    """One KPI card: icon + label, short value, full value, change pill."""
    big = str(value) if is_count else short_rupees(value)
    full = ("bank line%s not linked" % ("" if value == 1 else "s")) if is_count else rupees(value)
    if previous is None:
        pill = '<span class="pill pill-grey">First month</span>'
    else:
        text, direction = change_text(value, previous, is_count)
        if direction == 0:
            pill = '<span class="pill pill-grey">No change vs %s</span>' % previous_label
        else:
            good = (direction > 0) == up_is_good
            pill = '<span class="pill %s">%s %s vs %s</span>' % (
                "pill-good" if good else "pill-bad", "↑" if direction > 0 else "↓", text, previous_label)
    return ('<div class="card kpi" data-kpi="%s">'
            '<div class="kpi-top">%s<span class="kpi-label" title="%s">%s</span></div>'
            '<div class="kpi-value">%s</div><div class="kpi-full">%s</div>%s</div>'
            % (key, icon(icon_name, "icon-chip"), label, label, big, full, pill))


def kpi_grid(figures, previous, previous_month):
    """The 8 KPI cards, in 4 labelled groups of 2 (2 rows of 4)."""
    previous_label = short_month_label(previous_month)[:3] if previous_month else ""
    groups = []
    for group in dict.fromkeys(kpi[0] for kpi in KPIS):        # the 4 groups, in order
        cards = "".join(
            kpi_card(key, label, icon_name, figures[key], is_count, up_is_good,
                     previous[key] if previous else None, previous_label)
            for name, key, label, icon_name, is_count, up_is_good in KPIS if name == group)
        groups.append('<div><div class="kpi-group-title">%s</div><div class="kpi-pair">%s</div></div>'
                      % (group, cards))
    show('<div class="kpi-groups">%s</div>' % "".join(groups))


def recon_strip(matches, exceptions):
    """One line: how many links of each type, and exceptions of each type."""
    link_counts = matches["match_type"].value_counts() if not matches.empty else {}
    exc_counts = exceptions["exception_type"].value_counts() if not exceptions.empty else {}
    links = "".join('<span class="pill pill-%s">%s %d</span>' % (tone, kind, int(link_counts.get(kind, 0)))
                    for kind, tone in MATCH_TONES.items())
    excs = "".join('<span class="pill pill-%s">%s %d</span>' % (tone, name, int(exc_counts.get(kind, 0)))
                   for kind, (name, tone, _) in EXCEPTION_TYPES.items())
    show('<div class="card strip"><div class="strip-title">%sReconciliation this month</div>'
         '<div class="strip-group"><span class="strip-label">Links</span>%s</div>'
         '<div class="strip-group"><span class="strip-label">Exceptions</span>%s</div></div>'
         % (icon("fact_check"), links, excs))


# ================================================================ charts

def _chart_style(chart, height):
    """The same look for every chart: Inter, muted labels, light gridlines."""
    return (chart.properties(height=height, background="transparent")
            .configure(font="Inter, system-ui, sans-serif")
            .configure_view(strokeWidth=0)
            .configure_axis(labelColor=MUTED, titleColor=MUTED, gridColor=GRID, domainColor=GRID,
                            tickColor=GRID, labelFontSize=12, titleFontSize=12, titleFontWeight=500)
            .configure_legend(labelColor="#334155", labelFontSize=12, symbolType="square", orient="top",
                              title=None))


def chart_card(key, title, subtitle, chart, height):
    """A white card with a title, a one-line subtitle and an Altair chart."""
    with st.container(key="card_" + key):
        show('<div class="card-title">%s</div><div class="card-sub">%s</div>' % (title, subtitle))
        st.altair_chart(_chart_style(chart, height), width="stretch")


def trend_table(summary, months):
    rows = pd.DataFrame([{"month": m, **summary[m]} for m in months]).drop(columns="top_5_vendors")
    rows["label"] = rows["month"].map(short_month_label)        # "Jul 2026"
    return rows


def revenue_expenses_chart(summary, months):
    trend = trend_table(summary, months)
    flows = trend.melt(id_vars=["month", "label"], value_vars=["revenue", "expenses"],
                       var_name="figure", value_name="amount")
    flows["figure"] = flows["figure"].str.capitalize()
    flows["amount_text"] = flows["amount"].map(rupees)
    chart = alt.Chart(flows).mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, width={"band": 0.38}).encode(
        x=alt.X("label:N", title=None, sort=None, axis=alt.Axis(labelAngle=0, grid=False)),
        xOffset=alt.XOffset("figure:N", sort=["Revenue", "Expenses"]),
        y=alt.Y("amount:Q", title=None, axis=alt.Axis(labelExpr=AXIS_LAKH_CRORE, tickCount=4)),
        color=alt.Color("figure:N", scale=alt.Scale(domain=["Revenue", "Expenses"], range=[INDIGO, ORANGE])),
        tooltip=[alt.Tooltip("label:N", title="Month"), alt.Tooltip("figure:N", title="Figure"),
                 alt.Tooltip("amount_text:N", title="Amount")],
    )
    chart_card("revenue", "Revenue vs expenses", "Net of GST, from SAP invoices posted in each month", chart, 250)


def balance_chart(summary, months):
    trend = trend_table(summary, months)
    trend["balance_text"] = trend["closing_bank_balance"].map(rupees)
    base = alt.Chart(trend).encode(
        x=alt.X("label:N", title=None, sort=None, axis=alt.Axis(labelAngle=0, grid=False)),
        y=alt.Y("closing_bank_balance:Q", title=None, axis=alt.Axis(labelExpr=AXIS_LAKH_CRORE, tickCount=4)),
        tooltip=[alt.Tooltip("label:N", title="Month"), alt.Tooltip("balance_text:N", title="Closing balance")],
    )
    area = base.mark_area(line={"color": INDIGO, "strokeWidth": 2}, color=alt.Gradient(
        gradient="linear", x1=1, x2=1, y1=1, y2=0,
        stops=[alt.GradientStop(color="rgba(79,70,229,0.02)", offset=0),
               alt.GradientStop(color="rgba(79,70,229,0.28)", offset=1)]))
    points = base.mark_point(filled=True, size=70, color=INDIGO, stroke="white", strokeWidth=2)
    chart_card("balance", "Closing bank balance", "Balance on the last bank line of each month", area + points, 250)


def vendors_chart(vendors):
    if not vendors:
        with st.container(key="card_vendors"):
            show('<div class="card-title">Top 5 vendors</div>')
            empty_state("storefront", "No purchases this month", "No purchase invoices were posted in SAP.")
        return
    table = pd.DataFrame(vendors)
    table["short"] = table["net_amount"].map(short_rupees)
    table["full"] = table["net_amount"].map(rupees)
    top = float(table["net_amount"].max())
    base = alt.Chart(table).encode(
        y=alt.Y("vendor:N", title=None, sort="-x", axis=alt.Axis(labelLimit=240, labelFontSize=12.5,
                                                                  labelColor="#334155", ticks=False, domain=False)),
        x=alt.X("net_amount:Q", title=None, scale=alt.Scale(domain=[0, top * 1.22]),
                axis=alt.Axis(labelExpr=AXIS_LAKH_CRORE, tickCount=4)),
        tooltip=[alt.Tooltip("vendor:N", title="Vendor"), alt.Tooltip("full:N", title="Net purchases")],
    )
    bars = base.mark_bar(color=INDIGO, cornerRadiusEnd=4, height=20)
    labels = base.mark_text(align="left", dx=6, color="#334155", fontSize=12, fontWeight=600).encode(text="short:N")
    chart_card("vendors", "Top 5 vendors", "By net purchase amount (before GST) in the selected month",
               bars + labels, 230)


# ================================================================ tables and empty states

def empty_state(icon_name, title, text):
    show('<div class="empty">%s<div class="empty-title">%s</div><div class="empty-text">%s</div></div>'
         % (icon(icon_name), esc(title), esc(text)))


def missing_output(folder):
    show('<div class="card empty">%s<div class="empty-title">No MIS output yet</div>'
         '<div class="empty-text">Run the pipeline first: <code>run --input &lt;data folder&gt; --output %s</code>'
         ', then reload this page.</div></div>' % (icon("folder_off"), esc(folder)))


def pill(text, tone):
    return '<span class="pill pill-%s">%s</span>' % (tone, esc(text))


def html_table(headers, rows):
    """A styled, scrollable table. `rows` are lists of ready-made (escaped) HTML cells."""
    head = "".join("<th>%s</th>" % h for h in headers)
    body = "".join("<tr>%s</tr>" % "".join("<td>%s</td>" % cell for cell in row) for row in rows)
    show('<div class="table-wrap"><table class="data"><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>'
         % (head, body))


def download_button(table, file_name, key):
    st.download_button("Download CSV", table.to_csv(index=False).encode("utf-8"), file_name=file_name,
                       mime="text/csv", icon=":material/download:", key=key)


def search_rows(table, text, columns):
    """Rows where any of these columns contains the text (case ignored)."""
    if not text.strip():
        return table
    wanted = text.strip().upper()
    hit = False
    for column in columns:
        hit = hit | table[column].fillna("").str.upper().str.contains(wanted, regex=False)
    return table[hit]


def exception_type_cards(exceptions):
    counts = exceptions["exception_type"].value_counts() if not exceptions.empty else {}
    cards = "".join(
        '<div class="card type-card tone-%s">%s<div><div class="type-count">%d</div>'
        '<div class="type-name">%s</div></div></div>' % (tone, icon(icon_name), int(counts.get(kind, 0)), name)
        for kind, (name, tone, icon_name) in EXCEPTION_TYPES.items())
    show('<div class="type-cards">%s</div>' % cards)


def exceptions_tab(exceptions, month):
    exception_type_cards(exceptions)
    if exceptions.empty:
        empty_state("task_alt", "No exceptions this month", "Every record that could be checked was reconciled.")
        return
    left, middle, right = st.columns([2, 1, 1], vertical_alignment="bottom")
    search = left.text_input("Search", placeholder="Search record ID or note", key="exc_search",
                             label_visibility="collapsed")
    names = ["All types"] + [EXCEPTION_TYPES[k][0] for k in EXCEPTION_TYPES]
    chosen = middle.selectbox("Type", names, key="exc_type", label_visibility="collapsed")
    shown = search_rows(exceptions, search, ["record_id", "note"])
    if chosen != "All types":
        kind = [k for k, v in EXCEPTION_TYPES.items() if v[0] == chosen][0]
        shown = shown[shown["exception_type"] == kind]
    with right:
        download_button(shown, "exceptions_%s.csv" % month, "exc_download")

    show('<div class="table-count">Showing %d of %d exceptions</div>' % (len(shown), len(exceptions)))
    if shown.empty:
        empty_state("search_off", "Nothing found", "No exception matches this search.")
        return
    rows = []
    for _, row in shown.iterrows():
        name, tone, _ = EXCEPTION_TYPES.get(row["exception_type"], (row["exception_type"], "grey", ""))
        rows.append([pill(name, tone), '<span class="src">%s</span>' % esc(row["source"]),
                     '<span class="mono">%s</span>' % esc(row["record_id"]), esc(row["note"])])
    html_table(["Type", "Source", "Record ID", "Note"], rows)


def links_tab(matches, month):
    if matches.empty:
        empty_state("link_off", "No links this month", "There are no reconciliation links for this month.")
        return
    left, middle, middle2, right = st.columns([2, 1, 1, 1], vertical_alignment="bottom")
    search = left.text_input("Search", placeholder="Search invoice, voucher or bank line ID", key="link_search",
                             label_visibility="collapsed")
    kind = middle.selectbox("Link", ["All links", "SAP to Tally", "Tally to Bank"], key="link_kind",
                            label_visibility="collapsed")
    match_type = middle2.selectbox("Match type", ["All match types", "exact", "fuzzy", "review"], key="link_type",
                                   label_visibility="collapsed")
    shown = search_rows(matches, search, ["left_id", "right_id", "match_id"])
    if kind != "All links":
        shown = shown[shown["right_source"] == kind.split(" to ")[1].lower()]
    if match_type != "All match types":
        shown = shown[shown["match_type"] == match_type]
    with right:
        download_button(shown, "matches_%s.csv" % month, "link_download")

    show('<div class="table-count">Showing %d of %d links</div>' % (len(shown), len(matches)))
    if shown.empty:
        empty_state("search_off", "Nothing found", "No link matches these filters.")
        return
    rows = []
    for _, row in shown.iterrows():
        confidence = "%.0f%%" % (float(row["confidence"]) * 100)
        rows.append(['<span class="mono">%s</span>' % esc(row["match_id"]),
                     '<span class="src">%s</span><span class="mono">%s</span>' % (esc(row["left_source"]), esc(row["left_id"])),
                     '<span class="src">%s</span><span class="mono">%s</span>' % (esc(row["right_source"]), esc(row["right_id"])),
                     pill(row["match_type"], MATCH_TONES.get(row["match_type"], "grey")),
                     '<span class="mono">%s</span>' % confidence, esc(row["reason"])])
    html_table(["Match", "From", "To", "Type", "Confidence", "Reason"], rows)
