"""Opportunities optimizer: ranks occupations for one person by four criteria, each 0 to 1.

* demand: how many jobs there are and will be. 50% BLS projected openings a year, 30%
  projected growth to 2035, 20% this month's postings. Each is a percentile rank among
  occupations.
* scarcity: how hard employers find it to hire, so how much a qualified person is wanted.
  50% openings per worker (openings a year / employment), 50% the demand index (share of
  postings / share of employment). Percentiles, as above. Online postings over-represent
  office and tech jobs, which lifts their demand index.
* compensation: the BLS median wage (the posted median where BLS has none), as a percentile.
* accessibility: how reachable the job is for this person, not as a percentile. It starts
  from the skills fit (skill_profile.recommend, scaled so the best fit is 1, which already
  takes off 25% per level of schooling missing). It then keeps 90% per year of experience
  short of what most postings ask, and 70% when most postings require a license the resume
  doesn't show. With no resume, it is the schooling step alone, from a bachelor's degree.

The optimizer:

1. Constraints. Occupations below a minimum accessibility (0.35 by default) or under a
   minimum salary are left out, so the list holds jobs a person could get and would take.
2. Score. A weighted geometric mean of the four criteria (each floored at 0.02), with the
   person's weights. Unlike an average, it won't let one strength hide a near-zero: a
   high-paying job no one is hiring for, or a booming one out of reach, scores low.
3. Pareto front. An occupation is marked "no trade-off" when no other occupation beats it
   on all four criteria at once. These are the efficient choices, whatever the weights.
4. Diversity. At most three occupations from one SOC major group in the list, so it shows
   different paths rather than ten kinds of manager.
"""

import math
from collections import Counter

CRITERIA = ("demand", "scarcity", "compensation", "accessibility")
DEFAULT_WEIGHTS = {"demand": 25, "scarcity": 25, "compensation": 25, "accessibility": 25}
FLOOR = 0.02
MIN_ACCESS = 0.35
PER_GROUP = 3
EDUCATION_STEP = 0.75
EXPERIENCE_STEP = 0.9
LICENSE_FACTOR = 0.7
ASSUMED_EDUCATION = 3    # a bachelor's degree, when there is no resume


def percentiles(values):
    """Average-rank percentile (0 to 1) of each value among the known ones; None -> 0.5."""
    known = sorted(v for v in values if v is not None)
    if len(known) < 2:
        return [0.5 for _ in values]
    first, count = {}, Counter(known)
    for i, v in enumerate(known):
        first.setdefault(v, i)
    n = len(known) - 1
    return [0.5 if v is None else (first[v] + (count[v] - 1) / 2) / n for v in values]


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def accessibility(occ, skill_fit=None, years=None, credentials=(), education_level=None):
    """0 to 1: the scaled skills fit (or, with none, the schooling step from education_level
    or a bachelor's degree), then experience and license steps."""
    if skill_fit is None:
        edu = _num(occ.get("edu"))
        level = ASSUMED_EDUCATION if education_level is None else education_level
        value = EDUCATION_STEP ** max(0, round(edu) - level) if edu is not None else 0.75
    else:
        value = skill_fit
    need_years, exp_pct = _num(occ.get("exp_years")), _num(occ.get("exp_pct"))
    if years is not None and need_years and (exp_pct or 0) >= 50:
        value *= EXPERIENCE_STEP ** min(10, max(0.0, need_years - years))
    if (_num(occ.get("license_pct")) or 0) >= 50:
        required = {part.rsplit(" ", 1)[0] for part in str(occ.get("credentials_required") or "").split("; ") if part}
        if not required & set(credentials):
            value *= LICENSE_FACTOR
    return max(0.0, min(1.0, value))


def criteria(occupations, access):
    """{soc_code: {criterion: 0-1}} for occupations: rows with soc_code, openings, growth,
    postings, emp, demand_index, wage. access: {soc_code: 0-1}."""
    rows = list(occupations)
    col = {k: [_num(r.get(k)) for r in rows] for k in ("openings", "growth", "postings", "demand_index", "wage")}
    rate = [o / e if o is not None and (e := _num(r.get("emp"))) else None for r, o in zip(rows, col["openings"])]
    p = {k: percentiles(v) for k, v in col.items()}
    p_rate = percentiles(rate)
    out = {}
    for i, r in enumerate(rows):
        out[r["soc_code"]] = {
            "demand": 0.5 * p["openings"][i] + 0.3 * p["growth"][i] + 0.2 * p["postings"][i],
            "scarcity": 0.5 * p_rate[i] + 0.5 * p["demand_index"][i],
            "compensation": p["wage"][i],
            "accessibility": access.get(r["soc_code"], 0.0)}
    return out


def optimize(occupations, access, weights=None, min_access=MIN_ACCESS, min_salary=None, top=15, diverse=True):
    """The ranked list: [{soc_code, title, score, pareto, demand, scarcity, compensation,
    accessibility}], best first, under the constraints above."""
    weights = {k: max(0.0, float((weights or DEFAULT_WEIGHTS).get(k, 0))) for k in CRITERIA}
    total = sum(weights.values()) or 1.0
    rows = list(occupations)
    crit = criteria(rows, access)
    pool = []
    for r in rows:
        c = crit[r["soc_code"]]
        wage = _num(r.get("wage"))
        if c["accessibility"] < min_access or (min_salary and wage is not None and wage < min_salary):
            continue
        score = math.exp(sum(weights[k] / total * math.log(max(FLOOR, c[k])) for k in CRITERIA))
        pool.append({"soc_code": r["soc_code"], "title": r.get("title"), "score": round(score, 4),
                     **{k: round(c[k], 4) for k in CRITERIA}})
    # Pareto front among the feasible occupations: sorting by demand first means only
    # earlier rows can dominate a row.
    order = sorted(pool, key=lambda r: tuple(-r[k] for k in CRITERIA))
    front = []
    for r in order:
        r["pareto"] = not any(all(f[k] >= r[k] for k in CRITERIA) and any(f[k] > r[k] for k in CRITERIA)
                              for f in front)
        if r["pareto"]:
            front.append(r)
    ranked, groups = [], Counter()
    for r in sorted(pool, key=lambda r: -r["score"]):
        g = r["soc_code"][:2]
        if diverse and groups[g] >= PER_GROUP:
            continue
        groups[g] += 1
        ranked.append(r)
        if len(ranked) == top:
            break
    return ranked
