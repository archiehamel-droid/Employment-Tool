"""Which skills are in demand: O*NET's skills, knowledge areas and technologies, weighted by
how many jobs need them now and how fast those jobs are growing (BLS Employment Projections),
and, for technologies, how often employers name them in postings.

    python -m labor_jobs.skill_demand --outlook occupation_outlook.json --out output/dashboard/skill_demand.json

For each O*NET skill and knowledge area:

* openings: job openings a year (BLS, 2025-35) in occupations that rate it important
  (3.5 or more of 5 in O*NET), and the share of all openings that is.
* growth: projected employment growth of those occupations together, against 3.5% for
  all occupations: a skill needed mostly in growing jobs grows in demand.

For each technology:

* O*NET's own demand flags, which come from job postings: "hot" technologies are named often
  in postings across all jobs; "in demand" ones are named often in a given occupation's postings.
  openings counts the yearly openings in the occupations where it is in demand.
* posting_share: the share of this month's postings (the employment tool's) naming it, when
  postings are given.
"""

import argparse
import json
from pathlib import Path

import pandas as pd

from .soc_mapping import onet_file, read_onet

IMPORTANT = 3.5          # O*NET importance (1-5) for a skill to count as needed in an occupation
MIN_OCCUPATIONS = 3      # leave out technologies in demand in fewer occupations than this (unless posted)
TOP_TECHNOLOGIES = 60


def _onet(name, version, cache, user_agent, onet_dir=None):
    return read_onet(onet_file(name, version, cache, user_agent, onet_dir))


def _occupation_frame(outlook):
    """BLS detailed occupations with openings, start and end employment."""
    o = pd.DataFrame(outlook)
    o = o[o["soc_code"] != "00-0000"].copy()
    for c in ("openings", "emp_start", "emp_end"):
        o[c] = pd.to_numeric(o[c], errors="coerce")
    o["title"] = o["title"].astype(str).str.strip()
    return o.dropna(subset=["openings", "emp_start", "emp_end"]).set_index("soc_code")


def _summary(socs, occ, total_openings):
    rows = occ.loc[[s for s in socs if s in occ.index]]
    if rows.empty:
        return None
    start, end = rows["emp_start"].sum(), rows["emp_end"].sum()
    top = rows.sort_values("openings", ascending=False)["title"].head(3).tolist()
    return {"openings": round(float(rows["openings"].sum())),
            "share": round(100 * float(rows["openings"].sum()) / total_openings, 1),
            "growth": round(100 * (end - start) / start, 1) if start else None,
            "occupations": int(len(rows)), "examples": "; ".join(top)}


def element_demand(outlook, version, cache, user_agent, onet_dir=None):
    """Rows for O*NET's skills and knowledge areas."""
    occ = _occupation_frame(outlook)
    total = float(occ["openings"].sum())
    about = _onet("Content Model Reference.txt", version, cache, user_agent, onet_dir) \
        .set_index("Element Name")["Description"].to_dict()
    rows = []
    for kind, name in (("skill", "Skills.txt"), ("knowledge", "Knowledge.txt")):
        df = _onet(name, version, cache, user_agent, onet_dir)
        df = df[df["Scale ID"] == "IM"].assign(value=lambda d: pd.to_numeric(d["Data Value"], errors="coerce"),
                                                soc=lambda d: d["O*NET-SOC Code"].str[:7])
        # Detailed O*NET occupations average into their BLS occupation.
        by_soc = df.groupby(["Element Name", "soc"])["value"].mean().reset_index()
        for element, part in by_soc.groupby("Element Name"):
            s = _summary(part.loc[part["value"] >= IMPORTANT, "soc"], occ, total)
            if s:
                rows.append({"kind": kind, "name": element, "about": about.get(element, ""), **s})
    return rows


def technology_demand(outlook, version, cache, user_agent, postings=None, onet_dir=None):
    """Rows for technologies: O*NET's hot and in-demand flags, with openings in the occupations
    where each is in demand, and the share of postings naming it when postings are given
    (a frame with a technologies column, names separated by ';')."""
    occ = _occupation_frame(outlook)
    total = float(occ["openings"].sum())
    tech = _onet("Technology Skills.txt", version, cache, user_agent, onet_dir)
    tech = tech.assign(soc=tech["O*NET-SOC Code"].str[:7])
    share = {}
    if postings is not None and len(postings):
        names = postings["technologies"].dropna().astype(str).str.split(";")
        counts = pd.Series([t.strip() for ts in names for t in set(ts) if t.strip()]).value_counts()
        share = (100 * counts / len(postings)).round(2).to_dict()
    rows = []
    for name, part in tech.groupby("Example"):
        in_demand = part.loc[part["In Demand"] == "Y", "soc"].unique()
        posted = share.get(name)
        if len(in_demand) < MIN_OCCUPATIONS and not posted:
            continue
        s = _summary(in_demand, occ, total) or {"openings": 0, "share": 0.0, "growth": None, "occupations": 0,
                                               "examples": ""}
        rows.append({"kind": "technology", "name": name, "category": part["Commodity Title"].mode().iat[0],
                     "hot": bool((part["Hot Technology"] == "Y").any()), "posting_share": posted, **s})
    rows.sort(key=lambda r: (-(r["posting_share"] or 0), -r["openings"]))
    if share:   # with postings, keep the most-posted and the most in demand by O*NET
        by_onet = sorted(rows, key=lambda r: -r["openings"])[:TOP_TECHNOLOGIES]
        rows = rows[:TOP_TECHNOLOGIES] + [r for r in by_onet if r not in rows[:TOP_TECHNOLOGIES]]
    else:
        rows = sorted(rows, key=lambda r: -r["openings"])[:TOP_TECHNOLOGIES]
    return rows


def build(outlook, version, cache, user_agent, postings=None, onet_dir=None):
    return (element_demand(outlook, version, cache, user_agent, onet_dir)
            + technology_demand(outlook, version, cache, user_agent, postings, onet_dir))


def main(argv=None):
    p = argparse.ArgumentParser(prog="labor_jobs.skill_demand", description=__doc__.split("\n\n")[0])
    p.add_argument("--outlook", required=True, help="occupation_outlook.json from labor_jobs.dashboard")
    p.add_argument("--postings", help="postings_with_soc.csv from a main run, for technology posting shares")
    p.add_argument("--out", default="output/dashboard/skill_demand.json")
    p.add_argument("--cache", default="data/cache")
    p.add_argument("--onet-version", default="29_3")
    args = p.parse_args(argv)
    outlook = json.loads(Path(args.outlook).read_text())
    postings = pd.read_csv(args.postings, usecols=["technologies"], low_memory=False) if args.postings else None
    rows = build(outlook, args.onet_version, args.cache, "labor-jobs/1.0", postings)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(rows, separators=(",", ":")))
    print(f"{len(rows)} skills, knowledge areas and technologies -> {args.out}")


if __name__ == "__main__":
    main()
