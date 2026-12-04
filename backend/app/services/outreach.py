"""Agent outreach (Global AI Webinar playbook): ask university leaders and company leaders to circulate the free
webinar invitation to their students / employees.

Two separate databases by `campaign` (university | corporate) in outreach_contacts. Every person gets the approved
template once (email is unique), personalised, signed Sagar Yalgi, with a tracked registration link, the event details
and a one-click unsubscribe. Sending goes through the shared outbox (mailer worker):

  held     batch waiting for the owner's approval (batch 1)
  pending  approved; released into the outbox within OUTREACH_DAILY_CAP per UTC day
  queued → sent | failed     (email_messages)
  sent → bounced | replied   (IMAP watcher on contact@, which is copied in Reply-To)

CLI (inside the api container):
  python -m app.services.outreach import <file.json> [--agent NAME]
  python -m app.services.outreach queue --batch N [--limit N] [--campaign university|corporate] [--hold]
  python -m app.services.outreach approve --batch N
  python -m app.services.outreach preview --batch N [--to you@x]      (send copies of the held emails to you)
  python -m app.services.outreach report [--send]
  python -m app.services.outreach export <file.json>
"""
from __future__ import annotations

import asyncio
import email
import imaplib
import json
import logging
import random
import re
import sys
from datetime import datetime, timedelta, timezone
from email.header import decode_header, make_header
from email.utils import getaddresses, parseaddr

from sqlalchemy import func, select

from ..core.config import get_settings
from ..core.db import SessionLocal
from ..models import EmailMessage, OutreachContact as OC, Setting, Webinar, WebinarRegistration
from . import mail

log = logging.getLogger("uom.outreach")
WEBINAR_ID = "ai-quantum-2026"
IMAP_KEY = "outreach_imap_last_uid"
REPORT_KEY = "outreach_report_last_day"
BANNER = "/media/webinar/ai-quantum-2026/banner-landscape.png"
_next_gap = 0

CC = {"nigeria": "ng", "kenya": "ke", "south africa": "za", "ghana": "gh", "uganda": "ug", "tanzania": "tz", "rwanda": "rw",
      "zambia": "zm", "zimbabwe": "zw", "botswana": "bw", "mauritius": "mu", "ethiopia": "et", "egypt": "eg", "morocco": "ma",
      "namibia": "na", "malawi": "mw", "cameroon": "cm", "senegal": "sn", "india": "in", "united arab emirates": "ae",
      "saudi arabia": "sa", "qatar": "qa", "oman": "om", "kuwait": "kw", "bahrain": "bh", "united kingdom": "gb",
      "united states": "us", "australia": "au", "singapore": "sg", "malaysia": "my", "indonesia": "id", "philippines": "ph",
      "vietnam": "vn", "thailand": "th", "kazakhstan": "kz", "uzbekistan": "uz", "brazil": "br", "mexico": "mx"}

SUBJECT = {"university": "Free AI Webinar – Request to Share with Your Students",
           "corporate": "Free AI Webinar – An Opportunity for Your Employees"}

# Approved playbook wording (sections 2.9 and 3.9) — do not edit without the campaign owner.
BODY = {
    "university": [
        "We are organising a FREE webinar on 11 December 2026 covering Artificial Intelligence, Deep Tech, Emerging "
        "Technologies and Quantum Computing.",
        "We would appreciate it if you could kindly forward this invitation to your students, enabling them to understand "
        "the latest developments and opportunities in these exciting technology domains.",
        "Interested students can also explore further learning opportunities through our AI learning platform.",
        "Your support in sharing this initiative with your student community would be highly appreciated.",
    ],
    "corporate": [
        "We are organising a FREE webinar on 11 December 2026 covering Artificial Intelligence, Deep Tech, Emerging "
        "Technologies and Quantum Computing.",
        "We would appreciate your support in circulating this invitation among your employees and encouraging them to participate.",
        "The webinar will introduce participants to emerging technologies and their applications in the evolving business "
        "and professional landscape.",
        "Interested employees can also explore further learning opportunities through our AI learning platform.",
        "Thank you for your support.",
    ],
}
SIGNER = "Sagar Yalgi"


def now() -> datetime:
    return datetime.now(timezone.utc)


def src_code(c: OC) -> str:
    cc = CC.get((c.country or "").strip().lower(), "xx")
    return f"{'uni' if c.campaign == 'university' else 'corp'}-{cc}-{c.id[:6].lower()}"


def _lb() -> str | None:
    lb = get_settings().outreach_link_base
    return lb.rstrip("/") if lb else None


def reg_link(c: OC) -> str:
    return f"{_lb() or mail.base()}/webinar?src={src_code(c)}"


def unsub_url(c: OC) -> str:
    t = mail.token(c.id, "outreach")
    return f"{_lb()}/webinar/unsubscribe?t={t}" if _lb() else f"{mail.base()}/api/outreach/unsubscribe?t={t}"


def _public_images(html: str) -> str:
    """With a link base, serve the email's images from that site too (no LMS hostname anywhere in the mail)."""
    lb = _lb()
    if not lb:
        return html
    b = mail.base()
    return html.replace(f"{b}{BANNER}", f"{lb}/assets/webinar/banner-landscape.png").replace(f"{b}/brand/", f"{lb}/assets/webinar/")


def greeting(c: OC) -> str:
    n = (c.full_name or "").strip()
    if n:
        return f"Dear {n},"
    if "vice chancellor" in (c.designation or "").lower() and "deputy" not in (c.designation or "").lower():
        return "Dear Vice Chancellor,"
    return "Dear Sir/Madam,"


def render(w: Webinar, c: OC) -> tuple[str, str, str]:
    esc = mail.esc
    link = reg_link(c)
    who = "students" if c.campaign == "university" else "employees"
    paras = BODY[c.campaign]
    body = [f"<p>{esc(greeting(c))}</p>"] + [f"<p>{esc(p)}</p>" for p in paras]
    body.append(f'<p>Warm regards,<br><b>{SIGNER}</b><br><span style="color:{mail.MUTED};font-size:13px">Hibilter IT Systems Pvt. Ltd.</span></p>')
    # invitation block (title, time, registration link, banner) — what the recipient forwards
    body.append(
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:22px 0 6px;border:1px solid #E4EAF1;border-radius:10px">'
        f'<tr><td style="padding:16px 18px">'
        f'<div style="font-size:12px;letter-spacing:.12em;text-transform:uppercase;color:{mail.GOLD};font-weight:700">Free live webinar · invitation to share</div>'
        f'<div style="font-size:19px;font-weight:700;margin:6px 0 2px;color:{mail.INK}">{esc(w.title)}</div>'
        f'<div style="color:{mail.MUTED};font-size:13px">{esc(w.presenters)}</div>'
        f'<div style="margin:10px 0 4px;font-size:14px"><b>When:</b> {esc(w.when_text)}<br><b>Where:</b> {esc(w.where_text)} · {w.duration_min} minutes</div>'
        f'<p style="margin:14px 0 10px">{mail.button("Register free", link, gold=True)}</p>'
        f'<div style="font-size:13px;color:{mail.MUTED}">Registration link to share with your {who}: '
        f'<a href="{esc(link)}" style="color:{mail.VIOLET}">{esc(link)}</a></div>'
        f'<a href="{esc(link)}"><img src="{mail.base()}{BANNER}" width="100%" alt="{esc(w.title)} — {esc(w.when_text)}" '
        f'style="display:block;width:100%;max-width:544px;border:0;border-radius:8px;margin-top:12px"></a>'
        f'</td></tr></table>')
    footer = (f"You are receiving this one-time invitation because of your role at {esc(c.org_name)}. "
              f'We will not add you to any mailing list. <a href="{unsub_url(c)}" style="color:{mail.MUTED}">Don’t email me again</a>.')
    text = "\n\n".join([greeting(c)] + paras + [f"Warm regards,\n{SIGNER}\nHibilter IT Systems Pvt. Ltd."]) + (
        f"\n\n---\nFREE LIVE WEBINAR: {w.title}\n{w.presenters}\nWhen: {w.when_text}\nWhere: {w.where_text} · {w.duration_min} minutes\n"
        f"Register (link to share with your {who}): {link}\n\n"
        f"One-time invitation; you will not be added to a mailing list. Don't email me again: {unsub_url(c)}\n")
    return SUBJECT[c.campaign], _public_images(mail.layout(f"Free webinar on 11 December 2026 — please share with your {who}", "".join(body), footer)), text


def message_for(w: Webinar, c: OC, status: str, to: str | None = None) -> EmailMessage:
    subj, html, text = render(w, c)
    s = get_settings()
    u = unsub_url(c)
    return EmailMessage(kind="outreach" if not to else "test", to_email=to or c.email, subject=subj if not to else f"[PREVIEW] {subj}",
                        html=html, text=text, registration_id=c.id if not to else None, status=status,
                        headers={"_from_name": s.outreach_from_name, "_reply_to": s.outreach_reply_to, "_account": "outreach",
                                 "List-Unsubscribe": f"<{u}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"})


async def rerender() -> int:
    """Rebuild subject/body/headers of outreach mail not yet sent (after a template or link change)."""
    async with SessionLocal() as db:
        w = await db.get(Webinar, WEBINAR_ID)
        msgs = (await db.execute(select(EmailMessage).where(EmailMessage.kind == "outreach",
                                                            EmailMessage.status.in_(("held", "pending"))))).scalars().all()
        for m in msgs:
            c = await db.get(OC, m.registration_id)
            fresh = message_for(w, c, m.status)
            m.subject, m.html, m.text, m.headers = fresh.subject, fresh.html, fresh.text, fresh.headers
        await db.commit()
        return len(msgs)


# ---------- commands ----------
async def import_contacts(rows: list[dict], agent: str | None = None) -> dict:
    added = skipped = 0
    async with SessionLocal() as db:
        known = set((await db.execute(select(OC.email))).scalars().all())
        for r in rows:
            em = (r.get("email") or "").strip().lower()
            if not em or not mail_ok(em) or em in known:
                skipped += 1
                continue
            if (r.get("email_status") or "verified") != "verified":
                skipped += 1  # playbook: verified professional emails only
                continue
            if r.get("campaign") not in ("university", "corporate"):
                skipped += 1
                continue
            known.add(em)
            db.add(OC(webinar_id=WEBINAR_ID, campaign=r["campaign"], country=r.get("country"), org_name=r.get("org_name") or "",
                      industry=r.get("industry"), website=r.get("website"), full_name=r.get("full_name") or "",
                      first_name=r.get("first_name"), designation=r.get("designation"), email=em,
                      email_status=r.get("email_status"), linkedin=r.get("linkedin"), source_url=r.get("source_url"),
                      data_source=r.get("data_source") or "apollo", agent=agent, status="new"))
            added += 1
        await db.commit()
    return {"added": added, "skipped": skipped}


def mail_ok(e: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", e))


async def queue_batch(batch: int, limit: int | None, campaign: str | None, hold: bool) -> dict:
    async with SessionLocal() as db:
        w = await db.get(Webinar, WEBINAR_ID)
        q = select(OC).where(OC.status == "new")
        if campaign:
            q = q.where(OC.campaign == campaign)
        rows = (await db.execute(q.order_by(OC.campaign.desc(), OC.created_at, OC.id))).scalars().all()
        if limit and not campaign:  # balance universities and companies
            u = [r for r in rows if r.campaign == "university"]; c = [r for r in rows if r.campaign == "corporate"]
            rows, i = [], 0
            while len(rows) < limit and (u or c):
                src = u if (i % 2 == 0 and u) or not c else c
                rows.append(src.pop(0)); i += 1
        elif limit:
            rows = rows[:limit]
        st = "held" if hold else "pending"
        for c in rows:
            db.add(message_for(w, c, st))
            c.status, c.batch, c.queued_at = st, batch, now()
        await db.commit()
        return {"batch": batch, "queued": len(rows), "status": st}


async def approve(batch: int) -> int:
    async with SessionLocal() as db:
        ids = (await db.execute(select(OC.id).where(OC.batch == batch, OC.status == "held"))).scalars().all()
        msgs = (await db.execute(select(EmailMessage).where(EmailMessage.kind == "outreach", EmailMessage.status == "held",
                                                             EmailMessage.registration_id.in_(ids)))).scalars().all()
        for m in msgs:
            m.status, m.attempts, m.error, m.next_attempt_at = "pending", 0, None, None
        for c in (await db.execute(select(OC).where(OC.id.in_(ids)))).scalars().all():
            c.status = "pending"
        await db.commit()
        return len(msgs)


async def preview(batch: int, to: str) -> int:
    async with SessionLocal() as db:
        w = await db.get(Webinar, WEBINAR_ID)
        rows = (await db.execute(select(OC).where(OC.batch == batch).order_by(OC.campaign.desc(), OC.id))).scalars().all()
        for c in rows:
            m = message_for(w, c, "queued", to=to)
            m.subject = f"[PREVIEW → {c.email}] {SUBJECT[c.campaign]}"
            db.add(m)
        await db.commit()
        return len(rows)


# ---------- worker steps (called by the mailer) ----------
async def release() -> int:
    """Move approved outreach into the outbox, within the daily cap."""
    s = get_settings()
    if not mail.outreach_ready():
        return 0  # outreach must go from Sagar's own mailbox
    day0 = now().replace(hour=0, minute=0, second=0, microsecond=0)
    async with SessionLocal() as db:
        used = (await db.execute(select(func.count()).select_from(EmailMessage).where(
            EmailMessage.kind == "outreach", EmailMessage.status.in_(("queued", "sent", "failed")),
            func.coalesce(EmailMessage.sent_at, EmailMessage.created_at) >= day0))).scalar_one()
        room = s.outreach_daily_cap - used
        if room <= 0:
            return 0
        # pacing: one at a time, with a gap since the last attempt (bursts of near-identical mail get rejected as spam)
        busy = (await db.execute(select(func.count()).select_from(EmailMessage).where(
            EmailMessage.kind == "outreach", EmailMessage.status == "queued"))).scalar_one()
        if busy:
            return 0
        last = (await db.execute(select(func.max(func.coalesce(EmailMessage.sent_at, EmailMessage.next_attempt_at))).where(
            EmailMessage.kind == "outreach", EmailMessage.status.in_(("sent", "pending"))))).scalar()
        global _next_gap
        if last and (now() - last).total_seconds() < _next_gap:
            return 0
        _next_gap = s.outreach_min_gap_s + random.randint(0, 60)
        msgs = (await db.execute(select(EmailMessage).where(EmailMessage.kind == "outreach", EmailMessage.status == "pending")
                                 .order_by(EmailMessage.id).limit(1))).scalars().all()
        for m in msgs:
            m.status, m.next_attempt_at = "queued", None
        ids = [m.registration_id for m in msgs]
        if ids:
            for c in (await db.execute(select(OC).where(OC.id.in_(ids)))).scalars().all():
                c.status = "queued"
        await db.commit()
        return len(msgs)


async def on_sent(db, m: EmailMessage, message_id: str | None) -> None:
    if m.kind != "outreach" or not m.registration_id:
        return
    c = await db.get(OC, m.registration_id)
    if c:
        c.status, c.sent_at, c.message_id = "sent", now(), message_id


async def on_failed(db, m: EmailMessage) -> None:
    if m.kind != "outreach" or not m.registration_id:
        return
    c = await db.get(OC, m.registration_id)
    if c and c.status in ("queued", "pending"):
        c.status, c.followup_needed, c.followup_note = "failed", True, (m.error or "")[:300]


def _addr_set(msg) -> set[str]:
    out = set()
    for h in ("Final-Recipient", "Original-Recipient", "X-Failed-Recipients"):
        for v in msg.get_all(h, []):
            out.update(a.lower() for a in re.findall(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+", v))
    return out


def _text(msg, limit=600) -> str:
    for part in msg.walk():
        if part.get_content_type() == "text/plain" and not part.get_filename():
            try:
                t = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
            except Exception:
                continue
            t = re.split(r"\n(?:On .{5,80}wrote:|-----Original Message-----|From: )", t)[0]
            return re.sub(r"\s+", " ", t).strip()[:limit]
    return ""


def _scan_imap(last_uid: int, acct: str | None = None) -> tuple[int, list[dict]]:
    s = get_settings()
    M = imaplib.IMAP4_SSL(s.imap_host, s.imap_port, timeout=30)
    try:
        M.login(*mail.account(acct))
        M.select("INBOX", readonly=True)
        typ, data = M.uid("search", None, f"UID {last_uid + 1}:*")
        uids = [int(x) for x in (data[0] or b"").split() if int(x) > last_uid]
        events = []
        for u in uids[-300:]:
            typ, d = M.uid("fetch", str(u), "(BODY.PEEK[])")
            if not d or not isinstance(d[0], tuple):
                continue
            msg = email.message_from_bytes(d[0][1])
            frm = parseaddr(msg.get("From", ""))[1].lower()
            subj = str(make_header(decode_header(msg.get("Subject", ""))))
            refs = " ".join([msg.get("In-Reply-To", ""), msg.get("References", "")])
            is_dsn = msg.get_content_type() == "multipart/report" or re.match(r"(mailer-daemon|postmaster)@", frm)
            failed = set()
            if is_dsn:
                for part in msg.walk():
                    if part.get_content_type() == "message/delivery-status":
                        for sub in part.get_payload():
                            if re.search(r"Action:\s*failed", str(sub), re.I) or sub.get("Action", "").lower() == "failed":
                                failed |= _addr_set(sub)
                if not failed:
                    failed = _addr_set(msg) or set(a.lower() for a in re.findall(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+", _text(msg, 4000)))
            auto = bool(msg.get("Auto-Submitted", "no").lower() != "no" or re.search(r"out of (the )?office|automatic reply|autoreply|auto-reply", subj, re.I))
            events.append({"uid": u, "from": frm, "subject": subj, "refs": refs, "dsn": bool(is_dsn), "failed": sorted(failed),
                           "auto": auto, "snippet": _text(msg)})
        return (max(uids) if uids else last_uid), events
    finally:
        try:
            M.logout()
        except Exception:
            pass


async def watch_inbox() -> dict:
    """Bounces and replies: Sagar's mailbox (sender, Reply-To) and contact@ (earlier sends)."""
    out = {}
    accts = [(None, IMAP_KEY)] + ([("outreach", IMAP_KEY + "_outreach")] if mail.outreach_ready() else [])
    for acct, key in accts:
        out[acct or "main"] = await _watch(acct, key)
    return {k: v for k, v in out.items() if v}


async def _watch(acct: str | None, key: str) -> dict:
    s = get_settings()
    if not mail.configured():
        return {}
    async with SessionLocal() as db:
        st = await db.get(Setting, key)
        if st is None:  # first run: start from the current end of the inbox
            def _top():
                M = imaplib.IMAP4_SSL(s.imap_host, s.imap_port, timeout=30)
                M.login(*mail.account(acct)); M.select("INBOX", readonly=True)
                typ, d = M.uid("search", None, "ALL"); M.logout()
                ids = [int(x) for x in (d[0] or b"").split()]
                return max(ids) if ids else 0
            db.add(Setting(key=key, value={"uid": await asyncio.to_thread(_top)}))
            await db.commit()
            return {"init": True}
        last = int((st.value or {}).get("uid", 0))
        new_last, events = await asyncio.to_thread(_scan_imap, last, acct)
        if not events and new_last == last:
            return {}
        sent = (await db.execute(select(OC).where(OC.sent_at.is_not(None)))).scalars().all()
        by_email = {c.email: c for c in sent}
        by_mid = {c.message_id.strip("<>"): c for c in sent if c.message_id}
        n_b = n_r = 0
        for e in events:
            if e["dsn"]:
                for a in e["failed"]:
                    c = by_email.get(a)
                    if c and c.status not in ("bounced",):
                        c.status, c.bounced_at = "bounced", now()
                        c.followup_needed, c.followup_note = True, "Bounced — find another verified address"
                        n_b += 1
                continue
            c = next((by_mid[m] for m in re.findall(r"<([^>]+)>", e["refs"]) if m in by_mid), None) or by_email.get(e["from"])
            if not c:
                continue
            if e["auto"]:
                c.notes = ((c.notes or "") + f"\n[auto-reply {now():%d %b}] {e['subject']}: {e['snippet'][:200]}").strip()
                continue
            if c.status != "unsubscribed":
                c.status = "replied"
            c.replied_at = c.replied_at or now()
            c.reply_snippet = e["snippet"]
            c.followup_needed, c.followup_note = True, "Replied — Sagar to respond"
            n_r += 1
        st.value = {"uid": new_last}
        await db.commit()
        return {"bounced": n_b, "replied": n_r, "seen": len(events)}


# ---------- reporting ----------
async def summary(db) -> dict:
    rows = (await db.execute(select(OC))).scalars().all()
    regs = (await db.execute(select(WebinarRegistration.source).where(WebinarRegistration.webinar_id == WEBINAR_ID))).scalars().all()
    out = {}
    for camp in ("university", "corporate"):
        R = [r for r in rows if r.campaign == camp]
        pre = "uni-" if camp == "university" else "corp-"
        sent = [r for r in R if r.sent_at]
        d = {
            "organisations": len({r.org_name for r in R}),
            "contacts": len(R),
            "verified_emails": sum(1 for r in R if r.email_status == "verified"),
            "emails_sent": len(sent),
            "emails_bounced": sum(1 for r in R if r.status == "bounced"),
            "responses": sum(1 for r in R if r.replied_at),
            "followups_pending": sum(1 for r in R if r.followup_needed),
            "unsubscribed": sum(1 for r in R if r.unsubscribed_at),
            "awaiting_send": sum(1 for r in R if r.status in ("held", "pending", "queued")),
            "registrations_from_links": sum(1 for s in regs if (s or "").startswith(pre)),
            "by_country": {},
        }
        for r in R:
            k = r.country or "Unknown"
            b = d["by_country"].setdefault(k, {"contacts": 0, "sent": 0, "bounced": 0, "responses": 0})
            b["contacts"] += 1; b["sent"] += bool(r.sent_at); b["bounced"] += r.status == "bounced"; b["responses"] += bool(r.replied_at)
        if camp == "corporate":
            d["by_industry"] = {}
            for r in R:
                k = r.industry or "Unknown"
                d["by_industry"][k] = d["by_industry"].get(k, 0) + 1
        out[camp] = d
    return out


def report_html(sm: dict) -> tuple[str, str]:
    labels = [("organisations", "Organisations identified"), ("contacts", "Contacts identified"), ("verified_emails", "Verified emails"),
              ("emails_sent", "Emails sent"), ("emails_bounced", "Emails bounced"), ("responses", "Responses received"),
              ("followups_pending", "Follow-ups pending"), ("unsubscribed", "Opted out"), ("awaiting_send", "Awaiting send"),
              ("registrations_from_links", "Registrations via outreach links")]
    td = 'style="padding:5px 8px;border-bottom:1px solid #E4EAF1"'
    rows = "".join(f"<tr><td {td}>{l}</td><td {td} align=right><b>{sm['university'][k]}</b></td><td {td} align=right><b>{sm['corporate'][k]}</b></td></tr>" for k, l in labels)
    h = (f'<p style="font-size:18px;font-weight:600;margin:0 0 8px">Webinar outreach — daily report</p>'
         f'<table cellpadding=0 cellspacing=0 width="100%" style="font-size:14px"><tr><th align=left {td}>Particulars</th><th align=right {td}>University</th><th align=right {td}>Corporate</th></tr>{rows}</table>')
    for camp in ("university", "corporate"):
        bc = sm[camp]["by_country"]
        h += f'<p style="margin:16px 0 4px;font-weight:600">{camp.title()} — by country</p><p style="font-size:13px">' + ", ".join(
            f"{k}: {v['sent']}/{v['contacts']} sent" + (f", {v['bounced']} bounced" if v["bounced"] else "") + (f", {v['responses']} replied" if v["responses"] else "")
            for k, v in sorted(bc.items(), key=lambda x: -x[1]["contacts"])) + "</p>"
    text = "\n".join(f"{l}: university {sm['university'][k]} | corporate {sm['corporate'][k]}" for k, l in labels)
    return h, text


async def daily_report(force: bool = False) -> bool:
    s = get_settings()
    to = s.outreach_report_to or s.owner_notify_email
    t = now()
    if not to or not mail.configured() or (not force and t.hour < s.outreach_report_hour_utc):
        return False
    day = t.strftime("%Y-%m-%d")
    async with SessionLocal() as db:
        if not (await db.execute(select(func.count()).select_from(OC))).scalar_one():
            return False
        st = await db.get(Setting, REPORT_KEY)
        if not force and st and (st.value or {}).get("day") == day:
            return False
        sm = await summary(db)
        h, text = report_html(sm)
        for addr in [a.strip() for a in to.split(",") if a.strip()]:
            db.add(EmailMessage(kind="notice", to_email=addr, subject=f"Webinar outreach report — {t:%d %b %Y}",
                                html=mail.layout("Outreach daily report", h, "Daily report from the UoM Learning outreach worker."),
                                text=text, headers={}, status="queued"))
        if st:
            st.value = {"day": day}
        else:
            db.add(Setting(key=REPORT_KEY, value={"day": day}))
        await db.commit()
        return True


async def export(path: str) -> int:
    async with SessionLocal() as db:
        rows = (await db.execute(select(OC).order_by(OC.campaign, OC.country, OC.org_name))).scalars().all()
        sm = await summary(db)
    cols = [c.name for c in OC.__table__.columns]
    data = [{k: (v.isoformat() if isinstance(v, datetime) else v) for k in cols for v in [getattr(r, k)]} for r in rows]
    json.dump({"generated_at": now().isoformat(), "summary": sm, "contacts": data}, open(path, "w"), indent=1, default=str)
    return len(data)


async def _main(argv: list[str]) -> None:
    logging.basicConfig(level=logging.INFO)
    cmd = argv[0]
    opt = lambda k, d=None: argv[argv.index(k) + 1] if k in argv else d  # noqa: E731
    if cmd == "import":
        print(await import_contacts(json.load(open(argv[1])), agent=opt("--agent")))
    elif cmd == "queue":
        print(await queue_batch(int(opt("--batch")), int(opt("--limit")) if opt("--limit") else None, opt("--campaign"), "--hold" in argv))
    elif cmd == "approve":
        print({"approved": await approve(int(opt("--batch")))})
    elif cmd == "preview":
        print({"previews": await preview(int(opt("--batch")), opt("--to", get_settings().owner_notify_email))})
    elif cmd == "report":
        async with SessionLocal() as db:
            print(json.dumps(await summary(db), indent=1))
        if "--send" in argv:
            print({"sent": await daily_report(force=True)})
    elif cmd == "export":
        print({"exported": await export(argv[1])})
    elif cmd == "rerender":
        print({"rerendered": await rerender()})
    elif cmd == "watch":
        print(await watch_inbox())


if __name__ == "__main__":
    asyncio.run(_main(sys.argv[1:]))
