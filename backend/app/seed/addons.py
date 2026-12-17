"""Add-on packs: courses, avatars and programmes added after the initial demo seed (backend/app/seed/addons/*.json).

Idempotent upsert, safe on a live system: creates missing rows and refreshes avatar/course metadata, never deletes and never
touches learner progress. Runs at container start after app.seed.seed and before app.seed.content.
Run: python -m app.seed.addons"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from sqlalchemy import select

from ..core.db import SessionLocal
from ..models import Avatar, Course, Enrolment, Faculty, Programme, User

DIR = Path(__file__).parent / "addons"
CURRICULUM = Path(__file__).parent / "curriculum"


async def apply(db, pack: dict) -> dict:
    st = {"programmes": 0, "avatars": 0, "courses": 0, "enrolments": 0}
    for p in pack.get("PROGRAMMES", []):
        if not await db.get(Faculty, p["fac"]):
            continue
        if not await db.get(Programme, p["id"]):
            db.add(Programme(id=p["id"], faculty_id=p["fac"], name=p["name"], level=p["level"], years=p.get("years", 3)))
            st["programmes"] += 1
    await db.flush()
    # named staff for a pack's courses, e.g. a virtual lecturer; no password, so nobody can sign in as them
    for sf in pack.get("STAFF", []):
        row = await db.get(User, sf["id"])
        if not row:
            db.add(User(id=sf["id"], email=sf["email"].lower(), password_hash=None, role=sf.get("role", "lecturer"), name=sf["name"],
                        first=sf["first"], title=sf.get("title"), faculty_id=sf.get("fac")))
            st["staff"] = st.get("staff", 0) + 1
        else:
            row.name, row.first, row.title = sf["name"], sf["first"], sf.get("title")
    await db.flush()
    for a in pack.get("AVATARS", []):
        row = await db.get(Avatar, a["id"])
        fields = {k: a[k] for k in ("name", "short", "subject", "teach", "gender", "voice", "voice_id", "style", "portrait", "calib")}
        if not row:
            db.add(Avatar(id=a["id"], listen_portrait=a.get("listen_portrait"), status="active", **fields))
            st["avatars"] += 1
        else:
            for k, v in fields.items():
                setattr(row, k, v)
    await db.flush()
    for c in pack.get("COURSES", []):
        # a course goes live only once its curriculum file exists (no empty courses for students)
        if not await db.get(Faculty, c["fac"]) or not (CURRICULUM / f"{c['id']}.json").exists():
            continue
        meta = {k: c[k] for k in ("weeks", "format", "outcomes", "vf", "lang", "shown_lecturer") if k in c}
        row = await db.get(Course, c["id"])
        if not row:
            db.add(Course(id=c["id"], code=c["code"], title=c["title"], faculty_id=c["fac"], programme_id=c.get("prog"),
                          lecturer_id=c.get("lec"), credits=c.get("credits", 3), description=c.get("desc", ""), cover=c.get("cv", 1),
                          term=c.get("sem", "Semester 2 2026/27"), vf_enabled=bool(c.get("vf")), meta=meta,
                          status=c.get("status", "published")))
            st["courses"] += 1
        else:  # refresh descriptive fields; keep anything else stored in meta (e.g. presenter)
            row.title, row.description, row.vf_enabled = c["title"], c.get("desc", ""), bool(c.get("vf"))
            if c.get("lec") and await db.get(User, c["lec"]):
                row.lecturer_id = c["lec"]
            row.meta = {**(row.meta or {}), **meta}
            if c.get("status") == "draft":  # a held course stays hidden even after a restart
                row.status = "draft"
    await db.flush()
    want: dict[str, set[str]] = {cid: set(ids) for cid, ids in pack.get("ENROL", {}).items()}
    for cid, emails in pack.get("ENROL_EMAILS", {}).items():
        ids = (await db.execute(select(User.id).where(User.email.in_([e.lower() for e in emails])))).scalars()
        want.setdefault(cid, set()).update(ids)
    for cid, uids in want.items():
        if not await db.get(Course, cid):
            continue
        have = set((await db.execute(select(Enrolment.user_id).where(Enrolment.course_id == cid))).scalars())
        for u in sorted(uids - have):
            if await db.get(User, u):
                db.add(Enrolment(user_id=u, course_id=cid, progress=0, status="active"))
                st["enrolments"] += 1
    return st


async def run():
    async with SessionLocal() as db:
        for f in sorted(DIR.glob("*.json")):
            print(f.stem, await apply(db, json.loads(f.read_text())))
            await db.flush()
        await db.commit()


if __name__ == "__main__":
    asyncio.run(run())
