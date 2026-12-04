"""Agent outreach: public one-click opt-out + admin view (summary, contacts, approve batch, mark follow-up)."""
from __future__ import annotations

import csv
import io
import html as H
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.audit import audit
from ..core.db import get_db
from ..core.deps import require
from ..models import OutreachContact as OC, User
from ..services import mail, outreach

public = APIRouter(prefix="/api/outreach", tags=["outreach-public"])
router = APIRouter(prefix="/api/admin/outreach", tags=["admin-outreach"])
ADMIN = Depends(require("admin"))

PAGE = """<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Email preferences</title></head><body style="font-family:Segoe UI,Helvetica,Arial,sans-serif;background:#EEF2F6;margin:0">
<div style="max-width:480px;margin:60px auto;background:#fff;border-radius:12px;padding:28px">{body}</div></body></html>"""


async def _contact(db: AsyncSession, t: str) -> OC:
    cid = mail.check_token(t, "outreach")
    c = await db.get(OC, cid) if cid else None
    if not c:
        raise HTTPException(404, "This link isn't valid.")
    return c


@public.get("/unsubscribe", response_class=HTMLResponse)
async def unsub_page(t: str, db: AsyncSession = Depends(get_db)):
    c = await _contact(db, t)
    if c.unsubscribed_at:
        return PAGE.format(body="<h2>You’re all set</h2><p>We won’t email you again about this webinar.</p>")
    # a button (POST) rather than acting on GET, so link scanners can't opt people out
    return PAGE.format(body=f"""<h2>Stop these emails?</h2><p>{H.escape(c.email)} will not receive further emails about the webinar.</p>
<form method=post action="/api/outreach/unsubscribe?t={H.escape(t)}"><button style="background:#7C5CFF;color:#fff;border:0;
border-radius:8px;padding:12px 22px;font-size:15px;font-weight:600;cursor:pointer">Don’t email me again</button></form>""")


@public.post("/unsubscribe", response_class=HTMLResponse)
async def unsub(t: str, db: AsyncSession = Depends(get_db)):
    c = await _contact(db, t)
    if not c.unsubscribed_at:
        c.unsubscribed_at = datetime.now(timezone.utc)
        c.status = "unsubscribed"
        c.followup_needed = False
        await db.commit()
    return PAGE.format(body="<h2>Done</h2><p>You won’t receive further emails from us about this webinar. Thank you.</p>")


@router.get("/summary")
async def summary(db: AsyncSession = Depends(get_db), _: User = ADMIN):
    return await outreach.summary(db)


@router.get("/contacts.csv")
async def contacts_csv(campaign: str, db: AsyncSession = Depends(get_db), user: User = ADMIN):
    rows = (await db.execute(select(OC).where(OC.campaign == campaign).order_by(OC.country, OC.org_name))).scalars().all()
    cols = ["country", "org_name", "industry", "website", "full_name", "designation", "email", "email_status", "linkedin",
            "source_url", "status", "batch", "sent_at", "bounced_at", "replied_at", "followup_needed", "followup_note", "reply_snippet"]
    buf = io.StringIO(); w = csv.writer(buf); w.writerow(cols)
    for r in rows:
        w.writerow([getattr(r, c) for c in cols])
    await audit(db, user, "export", "outreach_contacts", campaign, detail={"rows": len(rows)}); await db.commit()
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="outreach-{campaign}.csv"'})


@router.post("/batches/{batch}/approve")
async def approve(batch: int, db: AsyncSession = Depends(get_db), user: User = ADMIN):
    n = await outreach.approve(batch)
    await audit(db, user, "approve", "outreach_batch", str(batch), detail={"emails": n}); await db.commit()
    return {"approved": n}


class Mark(BaseModel):
    followup_needed: bool | None = None
    followup_note: str | None = None
    replied: bool | None = None
    notes: str | None = None


@router.patch("/contacts/{cid}")
async def mark(cid: str, body: Mark, db: AsyncSession = Depends(get_db), user: User = ADMIN):
    c = await db.get(OC, cid)
    if not c:
        raise HTTPException(404, "Not found.")
    if body.followup_needed is not None:
        c.followup_needed = body.followup_needed
    if body.followup_note is not None:
        c.followup_note = body.followup_note
    if body.replied:
        c.replied_at = c.replied_at or datetime.now(timezone.utc); c.status = "replied"
    if body.notes is not None:
        c.notes = body.notes
    await audit(db, user, "update", "outreach_contact", cid, detail=body.model_dump(exclude_none=True)); await db.commit()
    return {"ok": True}
