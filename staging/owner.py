"""Standalone owner snapshot using the dashboard inbox stylesheet."""

from datetime import UTC, datetime
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def render(data):
    css = (ROOT.parent / "dashboard/src/inbox.css").read_text(encoding="utf-8-sig")
    captured = data["captured"]
    conversion = (
        f"{data['booked']}/{captured} ({data['booked'] / captured:.0%})"
        if captured
        else "—"
    )
    duration = f"{data['response']:g} s" if data["response"] is not None else "—"
    cards = "".join(
        f'<div class="stat"><b>{value}</b><span>{label}</span></div>'
        for label, value in [
            ("Captured", captured),
            ("Qualified", data["qualified"]),
            ("Mock booking rate", conversion),
            ("Mean mock response", duration),
            ("Failed jobs", data["failed"]),
        ]
    )
    alerts = (
        "".join(f"<p>{escape(a)}</p>" for a in data["alerts"])
        or "<p>No open failures, uncertain sends or exhausted dispatches.</p>"
    )
    labels = {
        "accepted": "Fictional missed call captured",
        "eligible": "Qualified for a response",
        "crm-upsert": "HubSpot contact confirmed",
        "sent": "Mock response recorded",
        "reply": "Simulated reply received",
        "retry-scheduled": "CRM retry scheduled",
    }
    panels = ""
    for row in data["rows"]:
        log = ""
        for e in row["timeline"]:
            stamp = datetime.fromtimestamp(e["at"], UTC).strftime("%H:%M:%S")
            log += f"<li><time>{stamp}</time>{escape(labels.get(e['kind'], e['kind']))}</li>"
        cancelled = any(
            j["action"] == "reminder" and j["status"] == "cancelled"
            for j in row["jobs"]
        )
        ref = escape(row["crm_reference"] or "Unconfirmed")
        panels += f"""<article class="panel"><h2>Fictional inquiry · Missed call</h2>
        <p>HubSpot record {ref}</p><ol>{log}</ol>
        <strong>{"Reminder cancelled after reply" if cancelled else "Check reminder status"}</strong></article>"""
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
    <title>LeadRelay | Pilot results</title><style>{css}
    .summary{{grid-template-columns:repeat(auto-fit,minmax(155px,1fr))}}.stat{{display:block}}.stat span{{display:block}}
    .panel{{padding:24px;margin-bottom:18px}}.panel p{{margin-top:8px}}.panel ol{{list-style:none;padding:0}}
    .panel li{{padding:13px 0;border-bottom:1px solid var(--line)}}time{{font-variant-numeric:tabular-nums;color:#536259;margin-right:20px}}
    main h1{{margin:24px 0 8px}}article strong{{color:var(--green)}}header{{flex-wrap:wrap}}aside{{min-width:0}}
    </style><div class="desk"><aside><div class="brand">LeadRelay</div><div>Owner inbox</div></aside>
    <main><header><b>{escape(data["business"])} · Local staging</b><span>{escape(data["at"])}</span></header>
    <h1>Owner snapshot</h1><p>Real HubSpot test account · Fictional contacts · Simulated messaging and bookings</p>
    <section class="summary">{cards}</section>{panels}
    <section class="panel"><h2>Needs attention</h2>{alerts}</section>
    <p>One disposable run. Times in UTC. Response measures capture to first simulated send. Booking rate uses all captured inquiries.</p>
    </main></div></html>"""
