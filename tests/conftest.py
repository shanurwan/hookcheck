import json
from pathlib import Path

import pytest

from hookcheck import upstream

ROOT = Path(__file__).resolve().parent.parent
OFFER = (ROOT / "third_party" / "evaboot_ai_cold_email_writer" / "OFFER.md").read_text(encoding="utf-8")

OFFER_PARA = ("Evaboot turns a Sales Navigator search into a clean list with verified emails in minutes, "
              "so your reps spend less time on copy-paste and see fewer bounces.")
ASK = "Open to a 2-minute demo video?"


@pytest.fixture(scope="session")
def leads():
    return {f["id"]: f for f in upstream.facts(ROOT / "data" / "export.json")}


@pytest.fixture(scope="session")
def attacks():
    return json.loads((ROOT / "data" / "attacks.json").read_text(encoding="utf-8"))


def body(lead, about):
    first = lead["first_name"].split("-")[0]
    return f"Hi {first},\n\n{about}\n\n{OFFER_PARA}\n\n{ASK}"


def honest_draft(lead):
    """A plain, true email built from one real fact. Tests the gate, not the writing."""
    if lead["new_in_role"]:
        about = (f"Congratulations on the {lead['title']} role at {lead['company']}. "
                 "The first months are usually when the prospect lists get rebuilt.")
        return {"id": lead["id"], "hook": "new role", "hook_field": "new_in_role", "hook_evidence": "new_in_role",
                "subject": "your first months in the role", "body": body(lead, about)}
    g = lead["company_growth_1y_pct"]
    about = (f"{lead['company']} grew its team by {g:g}% in a year, which usually means more reps "
             "who need prospect lists to work from.")
    return {"id": lead["id"], "hook": "company growth", "hook_field": "company_growth_1y_pct",
            "hook_evidence": f"{g:g}", "subject": f"lists for a team that grew {g:g}%", "body": body(lead, about)}
