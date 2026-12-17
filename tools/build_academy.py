#!/usr/bin/env python3
"""Build Learn course c12 "Hibilter Product Academy" from ~/product-training outputs (run on haow).

Writes: <stage>/academy.json, <stage>/c12.json, and the published studio media under
<media>/studio/out/c12/<item>/ (lecture.mp4, captions.vtt, poster.jpg, current.json).
NDA videos are never included: their product ids are read from <pt dir>/nda.txt
(one per line, kept on the build host only); the build refuses to run without it.
Usage: sudo python3 build_academy.py <product-training dir> <stage dir> <media root> [--dry]
"""
import json, re, shutil, subprocess, sys
from pathlib import Path

PT, STAGE, MEDIA = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
DRY = "--dry" in sys.argv
_nda = PT / "nda.txt"
if not _nda.is_file():
    sys.exit(f"missing {_nda}: list NDA product ids there (one per line)")
NDA = {l.strip() for l in _nda.read_text().splitlines() if l.strip()}
CID = "c12"

MODULES = [
    ("Module 1 · The shared intelligence: platform and governance", ["cil", "lobes", "pramana", "sakshi", "prakriya"]),
    ("Module 2 · AI for people, learning and service", ["saarthi", "hrms", "learn", "vaani", "conecta", "vikray"]),
    ("Module 3 · Operations, infrastructure and engineering", ["prizm", "pulse", "urja", "medha", "workspace", "gatepass"]),
    ("Module 4 · Documents, trials, buying and demand", ["cll", "forensics", "ctms", "kraya", "demandiq"]),
    ("Module 5 · Industry solutions", ["ind_bfsi", "ind_telecom", "ind_manufacturing", "ind_retail", "ind_energy", "ind_mining",
                                       "ind_healthcare", "ind_education", "ind_government", "ind_legal", "ind_cybersecurity",
                                       "ind_ott", "ind_space"]),
]


def run(*a):
    return subprocess.run(a, check=True, capture_output=True, text=True).stdout


def srt_cues(p: Path):
    cues = []
    for block in re.split(r"\n\s*\n", p.read_text(encoding="utf-8").strip()):
        lines = block.strip().splitlines()
        if len(lines) < 3 or "-->" not in lines[1]:
            continue
        def t(s):
            h, m, rest = s.strip().replace(",", ".").split(":")
            return int(h) * 3600 + int(m) * 60 + float(rest)
        a, b = lines[1].split("-->")
        cues.append({"t": round(t(a), 2), "end": round(t(b), 2), "text": " ".join(lines[2:]).strip()})
    return cues


def vtt(cues):
    def ts(x):
        h, r = divmod(x, 3600); m, s = divmod(r, 60)
        return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"
    return "WEBVTT\n\n" + "\n".join(f"{i+1}\n{ts(c['t'])} --> {ts(c['end'])}\n{c['text']}\n" for i, c in enumerate(cues))


def manual_body(pid: str) -> str | None:
    p = PT / "manuals" / pid / "manual.md"
    if not p.exists():
        return None
    out = []
    for ln in p.read_text(encoding="utf-8").splitlines():
        s = ln.strip()
        if s.startswith("![") or s.startswith("<img") or s.startswith("---") and not out:
            continue
        if not any(o.strip() for o in out) and re.match(r"^[a-z_]+:\s", s):
            continue  # front matter (key: value lines before the first heading)
        out.append(ln)
    body = "\n".join(out).strip()
    body = re.sub(r"^# .*\n+", "", body, count=1)  # Learn shows the item title already
    return body


def main():
    items_by_mod = []
    n = 0
    report = []
    for mtitle, pids in MODULES:
        items = []
        for pid in pids:
            assert pid not in NDA
            meta = json.loads((PT / "products" / f"{pid}.json").read_text())
            name, short, tag = meta["name"], meta.get("short") or meta["name"], meta["tagline"].replace("A-I", "AI")
            outd = PT / "out" / pid
            mp4 = [p for p in outd.glob("*_1080p.mp4") if "Captioned" not in p.name]
            srt = list(outd.glob("*_1080p.srt"))
            if len(mp4) != 1 or len(srt) != 1:
                raise SystemExit(f"{pid}: expected one clean mp4 + srt in {outd}, got {mp4} {srt}")
            dur = float(run("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(mp4[0])).strip())
            n += 1
            iid = f"{CID}-L{n}"
            industry = pid.startswith("ind_")
            title = f"{name}: industry solutions" if industry else f"{name}: product walkthrough"
            if industry:
                obj = [f"Name the main problems {name} organisations face",
                       f"Match each {name} problem to the Hibilter product that addresses it",
                       f"Explain the value and proof points to a {name} customer"]
                chips = [f"Which Hibilter products matter most for {name}?", f"What is the biggest pain point in {name}?",
                         f"How do we show value to a {name} customer?"]
            else:
                obj = [f"Describe who {short} is for and the problem it solves", f"Walk through how {short} works, end to end",
                       f"Name the use cases and industries where {short} fits"]
                chips = [f"What problem does {short} solve?", (f"How does {short} use the CIL?" if pid != "cil" else "How do products connect to the CIL?"), f"Which industries is {short} best for?"]
            items.append({"id": iid, "type": "video", "title": title[:90], "dur": max(1, round(dur / 60)), "objectives": obj,
                          "chips": chips, "chapters": [{"title": tag, "slide": {"kind": "cards", "heading": tag, "cards": []}, "narration": []}]})
            cues = srt_cues(srt[0])
            od = MEDIA / "studio" / "out" / CID / iid
            rel = f"/media/studio/out/{CID}/{iid}"
            manifest = {"ref": f"{CID}:{iid}", "course": CID, "item": iid, "title": title, "lecturer": "saarthi", "digest": pid,
                        "draft": False, "partial": False, "duration": round(dur, 2), "video_url": f"{rel}/lecture.mp4",
                        "poster_url": f"{rel}/poster.jpg", "captions_url": f"{rel}/captions.vtt", "chapters": [], "cues": cues,
                        "shots": [], "source": f"product-training/{pid}", "built_at": None}
            if not DRY:
                od.mkdir(parents=True, exist_ok=True)
                run("ffmpeg", "-y", "-v", "error", "-i", str(mp4[0]), "-c", "copy", "-movflags", "+faststart", str(od / "lecture.mp4"))
                (od / "captions.vtt").write_text(vtt(cues), encoding="utf-8")
                run("ffmpeg", "-y", "-v", "error", "-ss", "12", "-i", str(mp4[0]), "-frames:v", "1", "-q:v", "3", str(od / "poster.jpg"))
                if (od / "poster-v2.jpg").exists():  # hand-picked frame from tools/pick_posters.py (eyes open, mouth closed)
                    manifest["poster_url"] = f"{rel}/poster-v2.jpg"
                tmp = od / "current.json.tmp"
                tmp.write_text(json.dumps(manifest, indent=1))
                tmp.replace(od / "current.json")
            report.append(f"{iid} video {pid} {dur:.0f}s {len(cues)} cues")
            body = None if industry else manual_body(pid)
            if body:
                n += 1
                rid = f"{CID}-L{n}"
                words = len(body.split())
                items.append({"id": rid, "type": "reading", "title": f"{name}: user manual"[:90], "dur": round(words / 180) + 3,
                              "objectives": [f"Find your way around {short}", f"Complete the everyday {short} tasks step by step",
                                             f"Know the roles, controls and safeguards in {short}"],
                              "chips": [f"How do I get started with {short}?", f"Who can approve actions in {short}?",
                                        f"Where does {short} keep its audit trail?"], "body": body})
                report.append(f"{rid} reading {pid} {words} words")
        items_by_mod.append({"id": f"m{len(items_by_mod)+1}", "title": mtitle, "items": items})

    cur = {"course": CID, "presenter": "saarthi", "lang": "en", "modules": items_by_mod}
    pack = {
        "_note": "Hibilter Product Academy (c12): 22 product walkthroughs + user manuals and 13 industry videos from ~/product-training; "
                 "NDA videos excluded. Presenter Saarthi; videos are pre-produced studio manifests, no lines are voiced.",
        "AVATARS": [{"id": "saarthi", "name": "Saarthi", "short": "Saarthi", "subject": "Hibilter products and solutions",
                     "teach": "Hibilter products and industry solutions", "gender": "female", "voice": "Riya (ElevenLabs), Indian English",
                     "voice_id": "eleven:vYENaCJHl4vFKNDYPr8y", "style": "Story-led: a customer's problem, the product, then the proof",
                     "portrait": "/assets/portraits/saarthi.jpg",
                     "calib": {"lip": {"x": 0, "y": 0, "mw": 0, "chin": 0, "jaw": 0, "fade": 0, "amp": 0, "smile": 0},
                               "pos": "50% 30%", "pitch": 1, "rate": 1, "voiceHint": ["female", "en-IN"], "lang": "en"}}],
        "COURSES": [{"id": CID, "code": "CILL-HIB101", "title": "Hibilter Product Academy", "fac": "cill", "lec": "l2", "credits": 2,
                     "weeks": 5, "format": "Online, self-paced", "cv": 2, "sem": "Semester 2 2026/27", "lang": "en",
                     "desc": "Every Hibilter product in one place: a story-led walkthrough of each product with Saarthi, its user manual, "
                             "and how the products come together for thirteen industries."}],
        "ENROL": {CID: ["s1", "s2", "s3", "s4", "s22", "s25", "s29"]},
        "ENROL_EMAILS": {CID: ["demo.student@uom-trial.example"]},
    }
    STAGE.mkdir(parents=True, exist_ok=True)
    (STAGE / "c12.json").write_text(json.dumps(cur, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (STAGE / "academy.json").write_text(json.dumps(pack, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("\n".join(report))
    print(f"items {n}{' (dry run, no media written)' if DRY else ''}")


if __name__ == "__main__":
    main()
