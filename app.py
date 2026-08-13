
import io
from datetime import date, timedelta

import matplotlib.pyplot as plt
import pandas as pd
import requests
import streamlit as st
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image as RLImage

st.set_page_config(
    page_title="Ascent PDP Reports",
    page_icon="⚾",
    layout="wide",
)

st.title("ASCENT ATHLETE — PDP REPORTS")
st.caption("Search an athlete, choose the PDP package window, pull connected data, and generate the final report.")

GOLD = "#866D3B"

def get_secret(name, default=""):
    try:
        return st.secrets[name]
    except Exception:
        return default

def connection_status():
    return {
        "Hawkin": bool(get_secret("HAWKIN_REFRESH_TOKEN")),
        "TrackMan": all(bool(get_secret(k)) for k in [
            "TRACKMAN_TOKEN_URL",
            "TRACKMAN_DATA_URL",
            "TRACKMAN_CLIENT_ID",
            "TRACKMAN_CLIENT_SECRET",
            "TRACKMAN_USERNAME",
            "TRACKMAN_PASSWORD",
        ]),
        "HitTrax": all(bool(get_secret(k)) for k in ["HITTRAX_API_BASE", "HITTRAX_API_KEY"]),
        "Blast": all(bool(get_secret(k)) for k in ["BLAST_API_BASE", "BLAST_API_KEY"]),
    }

def make_chart(title, beginning, final, ylabel):
    fig, ax = plt.subplots(figsize=(6, 3))
    ax.bar(["Beginning", "Final"], [beginning, final])
    ax.set_title(title)
    ax.set_ylabel(ylabel)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=160, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf

def build_pdf(name, start_date, end_date, metrics, summary, sources):
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        rightMargin=40,
        leftMargin=40,
        topMargin=40,
        bottomMargin=40,
    )

    styles = getSampleStyleSheet()
    gold = colors.HexColor(GOLD)

    title = ParagraphStyle(
        "title",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=22,
        leading=26,
        textColor=colors.HexColor("#111111"),
        spaceAfter=8,
    )
    heading = ParagraphStyle(
        "heading",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=14,
        textColor=gold,
        spaceBefore=10,
        spaceAfter=8,
    )
    body = ParagraphStyle(
        "body",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=10.5,
        leading=14,
    )

    story = [
        Paragraph("ASCENT ATHLETE", title),
        Paragraph("FINAL PDP REPORT", title),
        Spacer(1, 0.1 * inch),
        Paragraph(name.upper(), ParagraphStyle("athlete", parent=title, textColor=gold)),
        Paragraph(f"{start_date.strftime('%b %d, %Y')} — {end_date.strftime('%b %d, %Y')}", body),
        Spacer(1, 0.25 * inch),
        Paragraph("PROGRAM SUMMARY", heading),
        Paragraph(summary, body),
        Spacer(1, 0.2 * inch),
        Paragraph("DATA SOURCES", heading),
        Paragraph(", ".join(sources) if sources else "Manual / demo data", body),
        Spacer(1, 0.25 * inch),
        Paragraph("TESTING RESULTS", heading),
    ]

    rows = [["Metric", "Beginning", "Final", "Change"]]
    for m in metrics:
        b, f = m["beginning"], m["final"]
        if b is None or f is None:
            continue
        d = f - b
        suffix = m.get("suffix", "")
        decimals = m.get("decimals", 1)
        sign = "+" if d > 0 else ""
        rows.append([
            m["label"],
            f"{b:.{decimals}f}{suffix}",
            f"{f:.{decimals}f}{suffix}",
            f"{sign}{d:.{decimals}f}{suffix}",
        ])

    if len(rows) == 1:
        rows.append(["No mapped metrics yet", "—", "—", "—"])

    table = Table(rows, colWidths=[2.2*inch, 1.2*inch, 1.2*inch, 1.4*inch])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), gold),
        ("TEXTCOLOR", (0,0), (-1,0), colors.white),
        ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
        ("GRID", (0,0), (-1,-1), 0.5, colors.HexColor("#D8D8D8")),
        ("ALIGN", (1,0), (-1,-1), "CENTER"),
        ("FONTSIZE", (0,0), (-1,-1), 9),
        ("TOPPADDING", (0,0), (-1,-1), 7),
        ("BOTTOMPADDING", (0,0), (-1,-1), 7),
    ]))
    story.append(table)

    usable = [m for m in metrics if m["beginning"] is not None and m["final"] is not None][:2]
    if usable:
        story += [Spacer(1, .3*inch), Paragraph("PROGRESSION", heading)]
        for m in usable:
            chart = make_chart(m["label"], m["beginning"], m["final"], m.get("suffix","").strip())
            story.append(RLImage(chart, width=6.2*inch, height=3.1*inch))
            story.append(Spacer(1, .1*inch))

    doc.build(story)
    buf.seek(0)
    return buf.getvalue()

def hawkin_fetch(athlete_name, start_date, end_date):
    refresh_token = get_secret("HAWKIN_REFRESH_TOKEN")
    base_url = get_secret("HAWKIN_BASE_URL", "https://cloud.hawkindynamics.com").rstrip("/")
    if not refresh_token:
        return {"metrics": {}, "note": "Hawkin token not configured"}

    token_resp = requests.get(
        f"{base_url}/api/token",
        headers={"Authorization": f"Bearer {refresh_token}"},
        timeout=20,
    )
    token_resp.raise_for_status()
    token_data = token_resp.json()
    access_token = token_data.get("access_token") or token_data.get("accessToken")
    if not access_token:
        raise RuntimeError("Hawkin did not return an access token.")

    headers = {"Authorization": f"Bearer {access_token}"}

    athletes_resp = requests.get(
        f"{base_url}/api/v1/athletes",
        headers=headers,
        timeout=20,
    )
    athletes_resp.raise_for_status()
    athletes_data = athletes_resp.json()
    athletes = athletes_data.get("data", athletes_data) if isinstance(athletes_data, dict) else athletes_data
    athletes = athletes or []

    q = athlete_name.strip().lower()
    match = None
    for a in athletes:
        full = str(
            a.get("name")
            or f"{a.get('firstName','')} {a.get('lastName','')}"
        ).strip()
        if q in full.lower():
            match = a
            break

    if not match:
        raise ValueError(f"No Hawkin athlete matched '{athlete_name}'")

    # We stop here until the exact test endpoint/schema from your Hawkin account is confirmed.
    return {
        "athlete_match": match,
        "metrics": {},
        "note": "Athlete match works. Exact Hawkin test-field mapping will be added once your account's test response is confirmed."
    }

status = connection_status()

st.subheader("Connections")
cols = st.columns(4)
for col, name in zip(cols, ["Hawkin", "TrackMan", "HitTrax", "Blast"]):
    with col:
        st.metric(name, "Ready" if status[name] else "Needs access")

st.divider()

c1, c2, c3 = st.columns([2,1,1])
with c1:
    athlete_name = st.text_input("Athlete name", placeholder="Dylan Jester")
with c2:
    package_weeks = st.selectbox("Package length", [4, 6, 8, 10, 12, 16], index=2)
with c3:
    end_date = st.date_input("Package end date", value=date.today())

start_date = end_date - timedelta(weeks=int(package_weeks))
st.caption(f"Package window: {start_date.strftime('%b %d, %Y')} → {end_date.strftime('%b %d, %Y')}")

demo_mode = st.checkbox("Use demo data until live vendor access is connected", value=True)

if "result" not in st.session_state:
    st.session_state.result = None

if st.button("PULL ATHLETE DATA", type="primary", use_container_width=True):
    if not athlete_name.strip():
        st.error("Enter an athlete name first.")
    else:
        result = {
            "athlete": athlete_name.strip(),
            "sources": [],
            "errors": [],
            "metrics": {}
        }

        if demo_mode:
            result["sources"].append("Demo data")
            result["metrics"] = {
                "bat_speed": {"beginning": 53.1, "final": 57.9},
                "exit_velocity": {"beginning": 76.4, "final": 82.2},
                "time_to_contact": {"beginning": 0.15, "final": 0.14},
                "pitch_velocity": {"beginning": 77.0, "final": 81.2},
                "strike_pct": {"beginning": 58.0, "final": 69.0},
                "peak_propulsion_force": {"beginning": 1763.0, "final": 1865.0},
            }
        else:
            if status["Hawkin"]:
                try:
                    h = hawkin_fetch(athlete_name.strip(), start_date, end_date)
                    result["sources"].append("Hawkin")
                    result["metrics"].update(h.get("metrics", {}))
                except Exception as e:
                    result["errors"].append(f"Hawkin: {e}")

            if status["TrackMan"]:
                result["sources"].append("TrackMan")
                result["errors"].append("TrackMan credentials are present, but your exact API schema still needs mapping.")

            if status["HitTrax"]:
                result["sources"].append("HitTrax")
                result["errors"].append("HitTrax credentials are present, but the vendor API schema still needs mapping.")

            if status["Blast"]:
                result["sources"].append("Blast")
                result["errors"].append("Blast credentials are present, but the vendor API schema still needs mapping.")

        st.session_state.result = result

result = st.session_state.result

if result:
    for e in result["errors"]:
        st.warning(e)

    defs = [
        ("Bat Speed", "bat_speed", " mph", 1),
        ("Exit Velocity", "exit_velocity", " mph", 1),
        ("Time to Contact", "time_to_contact", " sec", 2),
        ("Throwing Velocity", "pitch_velocity", " mph", 1),
        ("Strike %", "strike_pct", "%", 1),
        ("Peak Propulsion Force", "peak_propulsion_force", "", 0),
    ]

    report_metrics = []
    for label, key, suffix, decimals in defs:
        pair = result["metrics"].get(key, {})
        report_metrics.append({
            "label": label,
            "beginning": pair.get("beginning"),
            "final": pair.get("final"),
            "suffix": suffix,
            "decimals": decimals,
        })

    st.subheader("Report Metrics")
    preview_rows = []
    for m in report_metrics:
        b, f = m["beginning"], m["final"]
        preview_rows.append({
            "Metric": m["label"],
            "Beginning": b,
            "Final": f,
            "Change": None if b is None or f is None else f - b,
        })
    st.dataframe(pd.DataFrame(preview_rows), use_container_width=True, hide_index=True)

    improvements = []
    for m in report_metrics:
        b, f = m["beginning"], m["final"]
        if b is None or f is None:
            continue
        d = f - b
        if m["label"] == "Time to Contact" and d < 0:
            improvements.append(f"time to contact improved by {abs(d):.2f} sec")
        elif m["label"] != "Time to Contact" and d > 0:
            improvements.append(f"{m['label'].lower()} improved by {d:.{m['decimals']}f}{m['suffix']}")

    summary_default = (
        f"{result['athlete']} completed a {package_weeks}-week PDP package. "
        + ("; ".join(improvements) + "." if improvements else "Review the testing results below for beginning-to-final changes.")
    )
    summary = st.text_area("Coach summary", value=summary_default, height=120)

    pdf = build_pdf(
        result["athlete"],
        start_date,
        end_date,
        report_metrics,
        summary,
        result["sources"],
    )
    filename = "_".join(result["athlete"].split()) + "_Final_PDP_Report.pdf"

    st.download_button(
        "GENERATE / DOWNLOAD FINAL PDP REPORT",
        data=pdf,
        file_name=filename,
        mime="application/pdf",
        type="primary",
        use_container_width=True,
    )

with st.expander("Admin setup"):
    st.write(
        "This stable version always loads even when no vendor credentials are configured. "
        "Add vendor credentials in Streamlit → Manage app → Settings → Secrets. "
        "Do not place API keys or passwords in GitHub."
    )
