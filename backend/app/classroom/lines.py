"""Every sentence a digital lecturer speaks. Single source of truth for the engine and the voice/video render pipeline
(ported from the demo's `V` object and `voiceInventory()`)."""
from __future__ import annotations

import hashlib
from contextvars import ContextVar

# Language of the lecturer currently speaking ("en" | "ml"); set by the engine per request from the avatar (calib.lang).
LANG: ContextVar[str] = ContextVar("vf_lang", default="en")


def _ml() -> bool:
    return LANG.get() == "ml"


def adict(a) -> dict:
    """Avatar row → the dict the line builders use (spoken name and language come from calib)."""
    cal = a.calib or {}
    return {"id": a.id, "name": a.name, "short": a.short, "teach": a.teach, "subject": a.subject,
            "say": cal.get("say_name") or a.name, "lang": cal.get("lang", "en")}


def topic_of(lesson: dict) -> str | None:
    # the original AI lesson L1 keeps its pre-rendered wording
    return None if lesson.get("id") in (None, "L1") else lesson.get("title")

CONCEPT_ASK = {
    "subset": "how machine learning relates to AI as a whole",
    "data": "where a machine learning system gets its knowledge from",
    "rules": "how this differs from a programmer writing every rule",
    "aidef": "what AI as a field tries to do",
    "answer": "what information each label actually contains",
    "compare": "how the model uses that information while training",
    "mapping": "how inputs and labels are paired",
    "unfair": "what could happen to people who are under-represented",
}
GREETINGS = ["Good morning", "Good afternoon", "Good evening"]


def greeting(hour: int) -> str:
    if _ml():
        return "നമസ്കാരം"
    return "Good morning" if hour < 12 else "Good afternoon" if hour < 17 else "Good evening"


def welcome(g, n, a, topic=None):
    if _ml():
        return [f"{g}, {n}.", f"ഇന്നത്തെ ക്ലാസ്: {topic}." if topic else "ഇന്നത്തെ ക്ലാസിലേക്ക് സ്വാഗതം.", f"ഞാൻ {a.get('say', a['name'])}.",
                "ഈ വിഷയത്തിലൂടെ ഞാൻ നിങ്ങളെ നയിക്കാം, ഇടയ്ക്ക് ചില ചോദ്യങ്ങൾ ചോദിക്കും, ആശയങ്ങൾ മനസ്സിലാക്കാൻ സഹായിക്കുകയും ചെയ്യും."]
    if topic:
        return [f"{g}, {n}.", f"Welcome to today's session: {topic}.", f"I'm {a['name']}.",
                "I will guide you through the topic, ask you a few questions, and help you understand the concepts as we go along."]
    return [f"{g}, {n}.", "Welcome to today's session on Artificial Intelligence.", f"I'm {a['name']}.",
            "I will guide you through the topic, ask you a few questions, and help you understand the concepts as we go along."]


def resume(n):
    if _ml():
        return [f"വീണ്ടും സ്വാഗതം, {n}.", "കഴിഞ്ഞ തവണ പൂർത്തിയാക്കിയ ചെക്ക്‌പോയിന്റിൽ നിന്ന് നമുക്ക് തുടരാം."]
    return [f"Welcome back, {n}.", "Let's pick up from your last completed checkpoint."]


def ask_intro(seg, mandatory, n):
    if _ml():
        if seg == 0:
            return f"ഇനി, {n}, നിങ്ങൾക്ക് എത്രത്തോളം മനസ്സിലായി എന്ന് നോക്കാം."
        return f"അത് നമുക്കൊന്ന് പരിശോധിക്കാം, {n}." if mandatory else f"ഇതാ ഒരു ചെറിയ ഐച്ഛിക ചോദ്യം, {n}."
    if seg == 0:
        return f"Now, {n}, let me check your understanding."
    return f"Let me check that with you, {n}." if mandatory else f"Here is a quick optional check, {n}."


def question(cp):
    q = cp["question"].removeprefix("Optional check: ").removeprefix("ഐച്ഛിക ചോദ്യം: ")
    return q[0].upper() + q[1:]


TYPE_IT_EN = "Please type your answer in the box."
TYPE_IT_ML = "നിങ്ങളുടെ ഉത്തരം ബോക്സിൽ ടൈപ്പ് ചെയ്യൂ. മലയാളത്തിലോ ഇംഗ്ലീഷിലോ എഴുതാം."
TYPE_IT = TYPE_IT_EN


def type_it() -> str:
    return TYPE_IT_ML if _ml() else TYPE_IT_EN


def correct(n, cp):
    if _ml():
        return [f"മികച്ചത്, {n}.", "അത് ശരിയാണ്.", cp.get("ack") or cp["model"], "ഈ ധാരണയുടെ അടിസ്ഥാനത്തിൽ നമുക്ക് മുന്നോട്ട് പോകാം."]
    return [f"Excellent, {n}.", "That's right.", cp.get("ack") or cp["model"], "Let's build on that understanding."]


def maxed(n):
    if _ml():
        return [f"ശ്രമം തുടർന്നതിന് നന്ദി, {n}.", "ഇത് ഞാൻ മറ്റൊരു രീതിയിൽ വിശദീകരിക്കാം, എന്നിട്ട് നമുക്ക് ഒരുമിച്ച് മുന്നോട്ട് പോകാം."]
    return [f"Thank you for persevering, {n}.", "Let me explain this one a different way, and then we'll move on together."]


def partial(n, missing_id, concept_ask=None):
    if _ml():
        ask = (concept_ask or {}).get(missing_id)
        return [f"നല്ല തുടക്കം, {n}.", "ആശയത്തിന്റെ ഒരു പ്രധാന ഭാഗം നിങ്ങൾ കണ്ടെത്തി.",
                f"{ask} എന്നതു കൂടി വിശദീകരിക്കാമോ?" if ask else "കുറച്ചുകൂടി വിശദീകരിക്കാമോ?"]
    ask = (concept_ask or {}).get(missing_id) or CONCEPT_ASK.get(missing_id) or "a little more"
    return [f"Good start, {n}.", "You've identified an important part of the concept.", f"Can you also explain {ask}?"]


def unclear(n):
    if _ml():
        return [f"{n}, പറഞ്ഞത് എനിക്ക് കൃത്യമായി മനസ്സിലായില്ല.", "സ്വന്തം വാക്കുകളിൽ ഒരു പൂർണ്ണ വാക്യത്തിൽ വിശദീകരിക്കാമോ?"]
    return [f"I'm not quite sure I followed that, {n}.", "Could you explain it in a full sentence, in your own words?"]


def reversed_(n, hint):
    if _ml():
        return [f"നല്ല ശ്രമം, {n}, പക്ഷേ യഥാർത്ഥത്തിൽ ഇത് നേരെ തിരിച്ചാണ്.", hint, "ഒന്നുകൂടി ശ്രമിക്കാമോ?"]
    return [f"That's a useful attempt, {n}, but it's actually the other way round.", hint, "Would you like to try again?"]


def incorrect(n, hint):
    if _ml():
        return [f"നല്ല ശ്രമം, {n}.", "ഞാൻ ഒരു സൂചന തരാം.", hint, "ഒന്നുകൂടി ശ്രമിക്കാമോ?"]
    return [f"That's a useful attempt, {n}.", "Let me give you a hint.", hint, "Would you like to try again?"]


def reteach(cp):
    if _ml():
        return [cp["reteach"], "ഇനി, സ്വന്തം വാക്കുകളിൽ ഒന്നുകൂടി ശ്രമിക്കൂ."]
    return [cp["reteach"], "Now, have another go, in your own words."]


def next_seg(seg, total):
    if _ml():
        return ("വളരെ നല്ലത്. അടിസ്ഥാനം ഉറപ്പായി, ഇനി അടുത്ത ആശയത്തിലേക്ക് പോകാം."
                if seg == 1 else "നന്നായി. ഇന്നത്തെ പാഠത്തിന്റെ അവസാന ഭാഗം നോക്കാം.")
    return ("Perfect. Now that we have established the foundation, let's move to the next concept."
            if seg == 1 else "Well done. Let's look at the final part of today's lesson.")


def closing(lesson, n):
    return [l.replace("{name}", n) for l in lesson["closing"]]


def switched(n, a):
    if _ml():
        return [f"നമസ്കാരം, {n}.", f"ഞാൻ {a.get('say', a['name'])}.", "നമ്മൾ നിർത്തിയിടത്തു നിന്നു തന്നെ ഞാൻ തുടരാം."]
    return [f"Hello, {n}.", f"I'm {a['name']}.", "I'll continue exactly where we left off."]


SIDE_AI = ["Good question.", "I've put my answer on the screen for you."]
SIDE_CONTINUE = "Now, let me continue."
SIDE_AI_ML = ["നല്ല ചോദ്യം.", "എന്റെ ഉത്തരം സ്ക്രീനിൽ കാണിച്ചിട്ടുണ്ട്."]
SIDE_CONTINUE_ML = "ഇനി, നമുക്ക് തുടരാം."


def side_ai() -> list[str]:
    return SIDE_AI_ML if _ml() else SIDE_AI


def side_continue() -> str:
    return SIDE_CONTINUE_ML if _ml() else SIDE_CONTINUE


def preview(a):
    if _ml():
        return [f"നമസ്കാരം, ഞാൻ {a.get('say', a['name'])}.", f"ഞാൻ {a['teach']} പഠിപ്പിക്കുന്നു.", "ഇന്നത്തെ പാഠം നമുക്ക് തുടങ്ങാം."]
    return [f"Hello, I'm {a['name']}.", f"I teach {a['teach']}.", "Let's begin today's lesson."]


def line_hash(avatar_id: str, text: str, voice_ver: str = "kokoro-1") -> str:
    norm = " ".join(text.split())
    return hashlib.sha256(f"{avatar_id}|{voice_ver}|{norm}".encode()).hexdigest()[:40]


def inventory(lesson: dict, avatar: dict, names: list[str]) -> list[str]:
    """Every line this avatar can say in this lesson for the given learner first names."""
    tok = LANG.set(avatar.get("lang") or LANG.get())
    try:
        return _inventory(lesson, avatar, names)
    finally:
        LANG.reset(tok)


def _inventory(lesson: dict, avatar: dict, names: list[str]) -> list[str]:
    out: dict[str, None] = {}
    topic = topic_of(lesson)

    def add(x):
        for s in (x if isinstance(x, list) else [x]):
            if s:
                out[s] = None

    segs = lesson["segments"]
    for n in names:
        for g in GREETINGS:
            add(welcome(greeting({"Good morning": 9, "Good afternoon": 14, "Good evening": 19}[g]), n, avatar, topic))
        add(resume(n)); add(unclear(n)); add(maxed(n)); add(closing(lesson, n)); add(switched(n, avatar))
        for i, s in enumerate(segs):
            cp = s["checkpoint"]
            add(ask_intro(i, cp["mandatory"], n)); add(correct(n, cp))
            for c in cp["concepts"]:
                add(partial(n, c["id"], lesson.get("concept_ask")))
            for h in cp["hints"]:
                add(reversed_(n, h)); add(incorrect(n, h))
    for i, s in enumerate(segs):
        add(s["speech"]); add(s["simpler"]); add(question(s["checkpoint"])); add(reteach(s["checkpoint"]))
        if i:
            add(next_seg(i, len(segs)))
    add(type_it()); add(side_ai()); add(side_continue()); add(preview(avatar))
    add(list(lesson.get("side_answers", {}).values()))
    return list(out)
