"""Lightcast Open Skills: about 33,000 named skills (specialized skills, common skills and
certifications) as they appear in job postings and resumes, to widen the skills profile
(skill_profile.py) beyond O*NET's broad skills.

Access is free for non-commercial use but needs a client id and secret from Lightcast
(request them at https://lightcast.io/open-skills/access). Set them as environment variables,
never in files:

    LIGHTCAST_CLIENT_ID=... LIGHTCAST_CLIENT_SECRET=... \\
        python -m labor_jobs.lightcast --out output/dashboard/lightcast_skills.json

The Lightcast Open Skills taxonomy is used under the Lightcast Open Terms: wherever its skills
are shown, credit "Lightcast Open Skills" prominently with a link to the terms, and say the list
was changed (here: names lowercased for matching, and only names, types and links kept).
"""

import argparse
import json
import os
import re
import time
from pathlib import Path

import requests

TOKEN_URL = "https://auth.emsicloud.com/connect/token"
SKILLS_URL = "https://api.lightcast.io/skills/versions/latest/skills"
SCOPE = "lightcast_open_free"
TYPES = {"ST1": "specialized", "ST2": "common", "ST3": "certification"}
ATTRIBUTION = ("Skills from Lightcast Open Skills (lightcast.io/open-skills), used under the Lightcast Open Terms; "
               "names lowercased for matching.")
USER_AGENT = "labor-jobs/1.0"
# Names too ambiguous to find by themselves in a resume line.
MIN_KEY_LENGTH = 3
AMBIGUOUS = {"go", "r", "c", "excel", "access", "word", "outlook", "teams", "slack", "swift", "ruby", "rust", "spring",
             "chef", "puppet", "ansible", "flask", "express", "meteor", "ember", "backbone", "shell", "sales", "writing",
             "reading", "listening", "management", "leadership", "operations", "planning", "research", "learning",
             "communication", "communications", "presentation", "presentations", "teaching", "coaching", "sorting"}


def token(client_id, client_secret, session=None):
    s = session or requests
    r = s.post(TOKEN_URL, data={"client_id": client_id, "client_secret": client_secret,
                                "grant_type": "client_credentials", "scope": SCOPE},
               headers={"User-Agent": USER_AGENT}, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def fetch_skills(access_token, session=None):
    """[{id, name, type, url}] for every skill in the latest version."""
    s = session or requests
    for attempt in range(3):
        r = s.get(SKILLS_URL, params={"fields": "id,name,type,infoUrl"}, timeout=120,
                  headers={"Authorization": f"Bearer {access_token}", "User-Agent": USER_AGENT})
        if r.status_code != 429:
            break
        time.sleep(2 ** attempt)   # limit: 5 requests a second
    r.raise_for_status()
    return [{"id": d["id"], "name": d["name"], "type": TYPES.get((d.get("type") or {}).get("id"), "specialized"),
             "url": d.get("infoUrl")} for d in r.json()["data"]]


def key(name):
    """A name as matched: lowercase, words and + # . only, single spaces."""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9+#.]+", " ", name.lower())).strip(" .")


def export_rows(skills):
    """Dataset rows for the dashboard and skill_profile: n name, t type, k key, u link."""
    rows, seen = [], set()
    for s in sorted(skills, key=lambda s: s["name"]):
        keys = [key(re.sub(r"\s*\([^)]*\)", "", s["name"]))]   # "Python (Programming Language)" -> "python"
        keys += [key(a) for a in re.findall(r"\(([A-Z][A-Z0-9+#&-]{2,9})\)", s["name"])]   # "(ACLS)" -> "acls"
        for k in keys:
            if len(k) < MIN_KEY_LENGTH or k in AMBIGUOUS or k in seen:
                continue
            seen.add(k)
            rows.append({"n": s["name"], "t": s["type"], "k": k, "u": s.get("url")})
    return rows


def main(argv=None):
    p = argparse.ArgumentParser(prog="labor_jobs.lightcast", description=__doc__.split("\n\n")[0])
    p.add_argument("--out", default="output/dashboard/lightcast_skills.json")
    args = p.parse_args(argv)
    cid, secret = os.environ.get("LIGHTCAST_CLIENT_ID"), os.environ.get("LIGHTCAST_CLIENT_SECRET")
    if not (cid and secret):
        raise SystemExit("Set LIGHTCAST_CLIENT_ID and LIGHTCAST_CLIENT_SECRET (request access at "
                         "https://lightcast.io/open-skills/access).")
    rows = export_rows(fetch_skills(token(cid, secret)))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(rows, separators=(",", ":")))
    print(f"{len(rows)} Lightcast skills -> {args.out}\n{ATTRIBUTION}")


if __name__ == "__main__":
    main()
