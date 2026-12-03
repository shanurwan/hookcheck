"""The upstream ai-cold-email-writer helpers, vendored unchanged (MIT) in third_party/.

hookcheck builds its facts with upstream's own `facts()`, so the leads look exactly as they do to the
upstream agent, and it runs upstream's `check()` on the same drafts to show what that check lets through.
"""
import contextlib
import importlib.util
import io
import json
import tempfile
from pathlib import Path

_PATH = Path(__file__).resolve().parent.parent / "third_party" / "evaboot_ai_cold_email_writer" / "emails.py"
_spec = importlib.util.spec_from_file_location("upstream_emails", _PATH)
emails = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(emails)


def facts(export_path):
    return emails.facts(str(export_path))


def check(facts_list, drafts):
    """Run upstream `check` on in-memory data. Returns {lead id: [FAIL lines]} for the given drafts."""
    with tempfile.TemporaryDirectory() as d:
        fp, ep = Path(d) / "facts.json", Path(d) / "emails.json"
        ids = {x["id"] for x in drafts}
        fp.write_text(json.dumps([x for x in facts_list if x["id"] in ids]), encoding="utf-8")
        ep.write_text(json.dumps(drafts), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            emails.check(str(fp), str(ep))
    by_name = {x["name"]: x["id"] for x in facts_list}
    fails = {x["id"]: [] for x in drafts}
    for line in out.getvalue().splitlines():
        if not line.startswith("FAIL "):
            continue
        msg = line[5:]
        name = msg.split(":", 1)[0]
        if name in by_name and by_name[name] in fails:
            fails[by_name[name]].append(msg)
    return fails
