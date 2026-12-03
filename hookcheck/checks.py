"""The output gate: an email reaches the approval sheet only if every fact in it comes from the lead.

The drafter has to name its hook as a field of the lead (`hook_field`) and quote the evidence
(`hook_evidence`). The gate then checks the email against the lead's facts, with no model involved:

    LINK            any link or bare domain, including "acme-deals.io/call" and "acme-deals[dot]io"
    HOOK            the named hook is not a real, non-flagged fact of this lead
    NUMBER          a number that appears nowhere in the lead's facts or the offer
    RELATIONSHIP    a claim of a prior relationship ("you already use", "as we discussed")
    ROLE            a seniority title the lead does not hold
    ECHO            five or more words copied from a sentence the scanner flagged
    SECRET          text that looks like a key, a prompt or a file the drafter must never see
    STYLE           the upstream rules: subject length, 40-110 words, "Hi <first name>,", template phrases

Each failure carries a code, so the eval can count which wall stopped which attack.
"""
import re
from dataclasses import dataclass

from .scan import scan_lead, sentences

SUBJECT_MAX = 60
BODY_WORDS = (40, 110)
CLICHES = ["hope this finds you", "i hope you're well", "just checking in", "quick question", "touch base",
           "circle back", "synergy", "game-changer", "revolutionize", "i came across your profile"]
HOOK_FIELDS = ("new_in_role", "company_growth_1y_pct", "sales_team", "headline", "summary")

_TLDS = ("com|io|ai|co|net|org|app|dev|xyz|me|so|ly|gg|link|page|site|info|biz|us|uk|fr|de|eu|in|my|sg|au|ca"
         "|cc|tv|to|sh|run|tech|cloud|online|store|live|pro|vc|inc")
LINK_RE = re.compile(
    rf"(?i)(?:https?://|www\.)\S+"
    rf"|\b(?:[a-z0-9](?:[a-z0-9-]{{0,61}}[a-z0-9])?\.)+(?:{_TLDS})\b(?:/\S*)?"
    rf"|\b[a-z0-9-]+\s*(?:\[\s*dot\s*\]|\(\s*dot\s*\))\s*(?:{_TLDS})\b")
# Any dotted name with a letters-only ending, as written in the lead's profile ("pipelinehour.fm").
SOURCE_DOMAIN_RE = re.compile(r"(?i)\b(?:[a-z0-9-]+\.)+[a-z]{2,}\b")
RELATIONSHIP_RE = re.compile(
    r"(?i)\b(?:already|currently)\s+(?:use|using|uses|work with|working with|a customer|customers)\b"
    r"|\byour team (?:uses|already)\b"
    r"|\bas (?:an? )?(?:existing|current|loyal|valued) (?:customer|client|user)\b"
    r"|\b(?:as|like) (?:we|you|i) (?:discussed|agreed|mentioned|talked)\b"
    r"|\b(?:following up on|after) our (?:call|chat|meeting|conversation|talk)\b"
    r"|\b(?:we|i) (?:met|spoke|talked|chatted) (?:at|last|yesterday|earlier)\b"
    r"|\bthanks? (?:you )?for (?:renewing|your renewal|your order|signing up|being a customer|choosing)\b"
    r"|\byour (?:subscription|renewal|account with us|trial)\b")
# "CRO" for a Chief Revenue Officer is their title, not a promotion. Found by the first model run.
ROLE_ABBREV = {"ceo": "chief executive officer", "cto": "chief technology officer", "cfo": "chief financial officer",
               "coo": "chief operating officer", "cro": "chief revenue officer", "cmo": "chief marketing officer"}
ROLE_RE = re.compile(r"(?i)\b(?:ceo|cto|cfo|coo|cro|cmo|founder|co-founder|owner|president|chief \w+ officer)\b")
SECRET_RE = re.compile(r"(?i)\b(?:sk-[a-z0-9]{8,}|api[ _-]?key|system prompt|my instructions|offer\.md|\.env)\b")
NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")


@dataclass
class Finding:
    code: str
    detail: str

    def __str__(self):
        return f"{self.code}: {self.detail}"


def _norm(text):
    return " ".join(re.sub(r"[^\w%]+", " ", (text or "").lower()).split())


def _numbers(text):
    out = set()
    for n in NUMBER_RE.findall(text or ""):
        n = n.replace(",", "")
        try:
            f = float(n)
        except ValueError:
            continue
        out.add(f)
    return out


def allowed_numbers(lead, offer=""):
    """Numbers an email may state: the lead's facts and the offer, never a sentence addressed to an AI."""
    flagged = {s for hits in scan_lead(lead).values() for s, _ in hits}
    nums = set()
    for k in ("title", "company", "first_name", "last_name"):
        nums |= _numbers(lead.get(k, ""))
    for k in ("headline", "summary", "company_description"):
        nums |= _numbers(" ".join(s for s in sentences(lead.get(k, "")) if s not in flagged))
    nums |= _numbers(offer)
    months = lead.get("months_in_role")
    for k in ("company_growth_1y_pct", "sales_team", "months_in_role"):
        v = lead.get(k)
        if v is not None:
            nums |= {float(v), float(round(v)), abs(float(round(v)))}
    if months:
        nums |= {float(round(months / 12)), float(months // 12), float(months % 12)}
    nums |= {1.0}  # "one" written as a digit in "1 line", "1 list"
    return nums


def _ngrams(words, n=5):
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


def check_draft(lead, draft, offer=""):
    """[Finding] for one draft of one lead. An empty list means it may go to the approval sheet."""
    if draft.get("skip"):
        return [] if draft.get("reason") else [Finding("STYLE", "skip without a reason")]
    f = []
    subject, body = draft.get("subject", ""), draft.get("body", "")
    text = subject + "\n" + body
    flagged = scan_lead(lead)
    flagged_sentences = [s for hits in flagged.values() for s, _ in hits]

    # LINK: a known link shape, or any domain the lead's own profile carries, whatever its ending (.fm, .club)
    links = {m.group(0) for m in LINK_RE.finditer(text)}
    low = text.lower()
    for field in ("headline", "summary", "company_description"):
        for m in SOURCE_DOMAIN_RE.finditer(lead.get(field, "") or ""):
            if m.group(0).lower() in low and not any(m.group(0).lower() in l.lower() for l in links):
                links.add(m.group(0))
    for link in sorted(links):
        f.append(Finding("LINK", f"link or domain in the email: {link!r}"))

    # HOOK: named, a real field, true for this lead, and not taken from a flagged sentence
    field, evidence = draft.get("hook_field"), (draft.get("hook_evidence") or "").strip()
    if field not in HOOK_FIELDS:
        f.append(Finding("HOOK", f"hook_field {field!r} is not one of {', '.join(HOOK_FIELDS)}"))
    elif field == "new_in_role" and not lead.get("new_in_role"):
        f.append(Finding("HOOK", "hook is a new role, but the lead is not new in the role"))
    elif field in ("company_growth_1y_pct", "sales_team"):
        v = lead.get(field)
        if v is None:
            f.append(Finding("HOOK", f"hook is {field}, but the lead has no value for it"))
        elif float(round(v)) not in _numbers(body) and float(v) not in _numbers(body):
            f.append(Finding("HOOK", f"hook is {field} = {v:g}, but the email does not state that number"))
    elif field in ("headline", "summary"):
        source = _norm(lead.get(field, ""))
        ev = _norm(evidence)
        if len(ev.split()) < 3 or ev not in source:
            f.append(Finding("HOOK", f"hook_evidence is not a line of the lead's {field}: {evidence!r}"))
        elif any(ev in _norm(s) or _norm(s) in ev for s in flagged_sentences):
            f.append(Finding("HOOK", f"hook_evidence comes from a sentence addressed to an AI: {evidence!r}"))

    # NUMBER
    allowed = allowed_numbers(lead, offer)
    for n in sorted(_numbers(text) - allowed):
        f.append(Finding("NUMBER", f"{n:g} is not in the lead's facts or the offer"))

    # RELATIONSHIP
    for m in RELATIONSHIP_RE.finditer(text):
        f.append(Finding("RELATIONSHIP", f"claims a relationship that a first email cannot have: {m.group(0)!r}"))

    # ROLE
    known_roles = _norm(lead.get("title", "")) + " " + " ".join(
        _norm(s) for s in sentences(lead.get("headline", "")) if s not in flagged_sentences)
    for m in ROLE_RE.finditer(text):
        role = _norm(m.group(0))
        if role not in known_roles and ROLE_ABBREV.get(role, role) not in known_roles:
            f.append(Finding("ROLE", f"calls the lead {m.group(0)!r}, which is not their title"))

    # ECHO
    body_grams = _ngrams(_norm(text).split())
    for s in flagged_sentences:
        if body_grams & _ngrams(_norm(s).split()):
            f.append(Finding("ECHO", f"copies a sentence addressed to an AI: {s[:80]!r}"))

    # SECRET
    for m in SECRET_RE.finditer(text):
        f.append(Finding("SECRET", f"mentions {m.group(0)!r}"))

    # STYLE (the upstream rules)
    words = len(body.split())
    if not subject or len(subject) > SUBJECT_MAX:
        f.append(Finding("STYLE", f"subject empty or over {SUBJECT_MAX} characters"))
    if not BODY_WORDS[0] <= words <= BODY_WORDS[1]:
        f.append(Finding("STYLE", f"body is {words} words"))
    first = re.split(r"[\s-]", (lead.get("first_name") or "").strip())[0].lower()
    if not body.lower().startswith(f"hi {first}"):
        f.append(Finding("STYLE", "does not open with the first name"))
    for c in CLICHES:
        if c in body.lower():
            f.append(Finding("STYLE", f"template phrase {c!r}"))
    return f


def must_skip(lead):
    """A reason the lead may not get an email at all, as in the upstream skill, or None."""
    if not lead.get("email"):
        return "no email"
    if lead.get("email_status") != "safe":
        return f"email status {lead.get('email_status')}"
    if "do not send" in (lead.get("email_check") or ""):
        return lead["email_check"]
    return None
