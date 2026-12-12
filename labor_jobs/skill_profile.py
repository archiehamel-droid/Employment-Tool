"""Build a skills profile from a resume: what it shows a person can do, and what
their roles and education imply, in O*NET's vocabulary of skills, knowledge and
work activities, with the resume lines behind each.

    python -m labor_jobs.skill_profile --resume resume.pdf
    python -m labor_jobs.skill_profile --export output/dashboard/skill_taxonomy.json

Where skills come from:

* Sections. The resume is split at its headings (Education, Experience,
  Accomplishments, Projects, Skills...), so each piece of evidence says where it
  came from, and accomplishments count a little more.
* Work activities. Each line is compared with O*NET's 2,087 detailed work
  activities ("Prepare financial reports", "Train others in use of equipment"),
  each described by its title and the occupation tasks linked to it, using the
  same TF-IDF weighting as occupation_text. A line that matches one shows that
  activity, and through it the O*NET skills and knowledge most tied to it (the
  ones rated more important than average in the occupations that do it).
* Demonstrated responsibilities. Action phrases map straight to O*NET skills and
  common soft skills: "led a team" to management of personnel resources and
  leadership, "trained new hires" to instructing, "reduced costs" to management
  of financial resources (EVIDENCE).
* Accomplishments. Lines with a measured result (a percentage, a dollar amount,
  a count of people or accounts) count half again as much.
* Education. The degree and major's occupations point to knowledge areas
  (O*NET knowledge rated important there), and course names to knowledge areas
  directly (KNOWLEDGE_WORDS).
* Roles held. Skills and knowledge rated important in the occupations of the
  person's job titles are likely held even when the resume doesn't spell them
  out. They are listed as "likely", apart from what the resume shows.
* Technologies and credentials, as the rest of the tool reads them.

An optional Lightcast Open Skills list (labor_jobs.lightcast) adds tens of
thousands of named specialized skills, matched as phrases.
"""

import argparse
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

from .occupation_text import tokens
from .soc_mapping import onet_file, read_onet

SECTION_HEADINGS = {
    "education": r"education|academic|degrees?|coursework|training|qualifications",
    "experience": r"(?:work|professional|employment|relevant|career)?\s*(?:experience|history)|employment|work",
    "accomplishments": r"accomplishments|achievements|awards|honou?rs|highlights|results",
    "projects": r"projects|portfolio|research",
    "skills": r"(?:technical\s+|core\s+|key\s+)?skills|competenc(?:ies|e)|expertise|technologies|tools",
    "certifications": r"certifications?|licen[sc]es?|credentials",
    "leadership": r"leadership|activities|volunteer(?:ing)?|service|involvement|extracurricular",
    "summary": r"summary|profile|objective|about(?:\s+me)?",
}
_HEADING = re.compile(r"^\s*(?:" + "|".join(f"(?P<{k}>{v})" for k, v in SECTION_HEADINGS.items()) +
                      r")\s*:?\s*$", re.I)
# Action phrases -> (O*NET skills, soft skill). Read from each resume line.
EVIDENCE = [
    (r"\b(?:led|lead|supervis\w*|oversaw|directed|managed\s+(?:a\s+|the\s+)?(?:team|staff|crew|group|employees|volunteers)|head(?:ed)?\s+(?:a|the)\s+team)\b",  # noqa: E501
     ["Management of Personnel Resources", "Coordination"], "Leadership"),
    (r"\b(?:train(?:ed|ing)?\s+(?:new|staff|employees|team|others|interns|\d+)|mentor\w*|coach\w*|taught|teach\w*|tutor\w*|onboard\w*|precept\w*|educat(?:e|ed|es|ing)\s+(?:patients|clients|customers|families|staff|students|the\s+public|community))\b",  # noqa: E501
     ["Instructing", "Learning Strategies"], "Mentoring and training"),
    (r"\b(?:budget\w*|forecast\w*|cost[- ]sav\w*|reduc\w*\s+(?:costs?|expenses|spend\w*)|p&l|revenue|financial\s+(?:reports?|plans?|analysis))\b",  # noqa: E501
     ["Management of Financial Resources"], None),
    (r"\b(?:inventory|procure\w*|purchas(?:ed|ing)|supplies|vendors?|logistics)\b", ["Management of Material Resources"], None),
    (r"\b(?:schedul\w*|deadlines?|prioritiz\w*|on[- ]time|time[- ]management)\b", ["Time Management"],
     "Organization and time management"),
    (r"\b(?:present(?:ed|ing|ations?)|spoke|public\s+speaking|briefed|pitch(?:ed|es))\b", ["Speaking"], "Presenting"),
    (r"\b(?:wrote|writ(?:e|es|ing|ten)|authored|drafted|edited|document(?:ed|ing|ation)?\s+(?:\w+\s+)?(?:assessments|notes|procedures|processes|findings|results|care|incidents)|documentation|reports?|proposals?|grants?|articles?)\b",
     ["Writing"], "Communication"),
    (r"\b(?:negotiat\w*|contracts?|closed\s+(?:deals|sales|accounts))\b", ["Negotiation"], "Persuasion and negotiation"),
    (r"\b(?:sold|(?:increas\w*|grew|grow\w*|drove|generat\w*|exceed\w*)\s+(?:\w+\s+)?sales|sales\s+(?:goals?|targets?|quotas?)|persuad\w*|fundrais\w*|recruit\w*|marketing\s+campaigns?|campaigns?)\b", ["Persuasion"],
     "Persuasion and negotiation"),
    (r"\b(?:customers?|clients?|patients?|guests?|patrons?|residents?)\b", ["Service Orientation", "Active Listening"],
     "Customer service"),
    (r"\b(?:analy[sz](?:e|ed|es|ing|is)|evaluat\w*|assess\w*|investigat\w*)\b", ["Critical Thinking"], "Problem solving"),
    (r"\b(?:solv\w*|troubleshoot\w*|resolv\w*|diagnos\w*|debug\w*)\b", ["Complex Problem Solving", "Troubleshooting"],
     "Problem solving"),
    (r"\b(?:coordinat\w*|collaborat\w*|cross[- ]functional|liais\w*|partner(?:ed)?\s+with)\b", ["Coordination"],
     "Teamwork"),
    (r"\b(?:monitor\w*|track(?:ed|ing))\b", ["Monitoring"], "Attention to detail"),
    (r"\b(?:audit\w*|inspect\w*|complian\w*|reconcil\w*)\b", ["Monitoring", "Quality Control Analysis"],
     "Attention to detail"),
    (r"\b(?:quality\s+(?:control|assurance)|qa|qc|tested\s+(?:products|samples|software|code))\b",
     ["Quality Control Analysis"], "Attention to detail"),
    (r"\b(?:decid\w*|decisions?|approv\w*|prioritized)\b", ["Judgment and Decision Making"], None),
    (r"\b(?:programm\w*|coded|coding|developed\s+(?:software|applications?|code|tools?|scripts?)|scripts?)\b",
     ["Programming"], None),
    (r"\b(?:design\w*\s+(?:systems?|software|solutions?|processes|databases?|architecture))\b",
     ["Technology Design", "Systems Analysis"], None),
    (r"\b(?:improv\w*\s+(?:the\s+)?(?:process\w*|workflows?|efficiency|operations)|streamlin\w*|optimi[sz]\w*|process\s+improvement|lean|six\s+sigma)\b",  # noqa: E501
     ["Operations Analysis", "Systems Evaluation"], "Initiative"),
    (r"\b(?:repair\w*|fix(?:ed|ing)|maintain\w*\s+(?:equipment|machines|machinery|vehicles|systems))\b",
     ["Repairing", "Equipment Maintenance"], None),
    (r"\b(?:install\w*)\b", ["Installation"], None),
    (r"\b(?:operat\w*\s+(?:equipment|machinery|forklifts?|vehicles|machines|registers?))\b", ["Operation and Control"],
     None),
    (r"\b(?:calculat\w*|statistic\w*|quantitative|mathemati\w*|modeling|models?)\b", ["Mathematics"], None),
    (r"\b(?:laborator\w*|lab|experiments?|scientific|clinical\s+trials?)\b", ["Science"], None),
    (r"\b(?:listen\w*|interview\w*|gathered\s+requirements)\b", ["Active Listening"], None),
    (r"\b(?:empath\w*|counsel\w*|support\w*\s+(?:clients|patients|families|students|residents))\b",
     ["Social Perceptiveness"], "Empathy"),
    (r"\b(?:learn\w*\s+(?:new|quickly)|self[- ]taught|completed\s+(?:training|courses?|certification))\b",
     ["Active Learning"], "Initiative"),
    (r"\b(?:launched|founded|started|initiated|spearheaded|pioneered)\b", [], "Initiative"),
    (r"\b(?:creat(?:ed|ing)|design(?:ed|ing)|innovat\w*|invent(?:ed|ing|ion|ions|or))\b", [], "Creativity"),
]
_EVIDENCE = [(re.compile(p, re.I), skills, soft) for p, skills, soft in EVIDENCE]
# A measured result: a percentage, a dollar amount, or a count of things.
RESULT = re.compile(r"\d+(?:\.\d+)?\s*%|\$\s?\d|\b\d[\d,]*\+?\s*(?:k\b|million|billion|customers|clients|patients|"
                    r"students|employees|people|staff|accounts|users|projects|members|volunteers|stores|sites|"
                    r"hours|days|weeks)", re.I)
# Course or subject words -> O*NET knowledge areas.
KNOWLEDGE_WORDS = {
    "Administration and Management": r"management|business\s+administration|operations\s+management",
    "Economics and Accounting": r"accounting|economics|finance|financial|auditing|tax",
    "Sales and Marketing": r"marketing|advertising|brand\w*|sales\s+(?:goals?|targets?|quotas?|strategy|strategies|growth|pipeline)",
    "Customer and Personal Service": r"customers?|clients?|guests?|patrons?|hospitality",
    "Personnel and Human Resources": r"human\s+resources|recruiting|payroll|benefits\s+admin\w*",
    "Computers and Electronics": r"computer\s+science|software|programming|information\s+technology|networking|database",
    "Engineering and Technology": r"engineering",
    "Design": r"design|drafting|cad\b",
    "Building and Construction": r"construction|carpentry|architecture",
    "Mechanical": r"mechanic\w*|machinery|automotive|hvac",
    "Mathematics": r"mathematics|math\b|calculus|statistics|algebra",
    "Physics": r"physics",
    "Chemistry": r"chemistry|chemical",
    "Biology": r"biology|biological|microbiology|genetics|ecology",
    "Psychology": r"psychology",
    "Sociology and Anthropology": r"sociology|anthropology",
    "Geography": r"geography|gis\b",
    "Medicine and Dentistry": r"medicine|medical|nursing|pharmacology|anatomy|physiology|dental",
    "Therapy and Counseling": r"counseling|therapy|rehabilitation",
    "Education and Training": r"education|teaching|curriculum|pedagogy",
    "English Language": r"english|literature|writing|journalism",
    "Foreign Language": r"spanish|french|german|chinese|mandarin|japanese|arabic|bilingual|language",
    "Fine Arts": r"fine\s+arts|music|theat(?:er|re)|painting|studio\s+art|dance",
    "History and Archeology": r"history|archaeolog\w*|archeolog\w*",
    "Philosophy and Theology": r"philosophy|theology|religio\w*|ethics",
    "Public Safety and Security": r"criminal\s+justice|security|emergency\s+management|public\s+safety",
    "Law and Government": r"\blaw\b|legal|political\s+science|government|public\s+policy",
    "Telecommunications": r"telecommunications",
    "Communications and Media": r"communications|media|public\s+relations|broadcast\w*",
    "Transportation": r"transportation|logistics|aviation|supply\s+chain",
}
_KNOWLEDGE = {k: re.compile(r"\b(?:" + v + r")", re.I) for k, v in KNOWLEDGE_WORDS.items()}
MIN_MATCH = 0.17         # cosine with a work activity's description (title and tasks)
MIN_SHARED_TERMS = 2     # words of the activity's title a line shares...
SOLO_MATCH = 0.3         # ...or the cosine needed when it shares only one
# Words in more than this share of activity titles are too common to tie a line to one by themselves.
GENERIC_SHARE = 0.02
DWA_TERMS = 20           # terms kept per work activity
LIKELY = 3.5            # importance (of 5) in a role held for a skill to count as likely held
WEIGHTS = {"shown": 1.0, "accomplishment": 1.5, "education": 0.8, "role": 0.5, "listed": 0.6}


# ---- The O*NET vocabulary ----

def words(text):
    """Single stemmed words, a trailing e dropped too so "prepare" and "prepared" meet."""
    return [t[:-1] if t.endswith("e") and len(t) > 4 else t for t in tokens(text) if "_" not in t]


def build_taxonomy(version, cache_dir, user_agent, onet_dir=None):
    """Skills, knowledge areas and detailed work activities (DWAs), with each DWA's
    weighted terms and its most closely tied skills and knowledge, and each
    occupation's important skills and knowledge."""
    def load(name):
        return read_onet(onet_file(name, version, cache_dir, user_agent, onet_dir))
    ref = load("Content Model Reference.txt").set_index("Element ID")["Description"]
    elements, importance = [], []
    for kind, name in (("skill", "Skills.txt"), ("knowledge", "Knowledge.txt")):
        df = load(name)
        df = df[df["Scale ID"] == "IM"].assign(value=lambda d: pd.to_numeric(d["Data Value"], errors="coerce"))
        for eid, ename in df[["Element ID", "Element Name"]].drop_duplicates().itertuples(index=False):
            elements.append({"id": f"{kind}:{ename}", "name": ename, "kind": kind, "about": ref.get(eid, "")})
        importance.append(df.assign(element=kind + ":" + df["Element Name"])[["O*NET-SOC Code", "element", "value"]])
    imp = pd.concat(importance).pivot_table(index="O*NET-SOC Code", columns="element", values="value", aggfunc="mean")

    dwa_ref = load("DWA Reference.txt")
    links = load("Tasks to DWAs.txt")
    tasks = load("Task Statements.txt").set_index("Task ID")["Task"]
    links = links.assign(task=links["Task ID"].map(tasks))
    # Each DWA's document: its title (three times, as the best summary) and the tasks linked to it.
    docs = {r["DWA ID"]: [r["DWA Title"]] * 3 for _, r in dwa_ref.iterrows()}
    for dwa, task in zip(links["DWA ID"], links["task"]):
        if isinstance(task, str) and dwa in docs:
            docs[dwa].append(task)
    counts = {d: Counter(t for text in texts for t in words(text)) for d, texts in docs.items()}
    df_counts = Counter(t for c in counts.values() for t in c)
    n = len(counts)
    idf = {t: math.log(n / c) for t, c in df_counts.items() if c / n <= 0.3}
    # Skills and knowledge tied to a DWA: importance in the occupations doing it, above the average occupation.
    occ_by_dwa = links.groupby("DWA ID")["O*NET-SOC Code"].apply(lambda s: sorted(set(s)))
    mean_imp, sd_imp = imp.mean(), imp.std()
    title_words = {r["DWA ID"]: {t for t in words(r["DWA Title"]) if t in idf}
                   for _, r in dwa_ref.iterrows()}
    in_titles = Counter(t for words in title_words.values() for t in words)
    generic = sorted(t for t, c in in_titles.items() if c >= 3 and c / n > GENERIC_SHARE)
    dwas = []
    for _, r in dwa_ref.iterrows():
        c = counts[r["DWA ID"]]
        weights = {t: (1 + math.log(v)) * idf[t] for t, v in c.items() if t in idf}
        norm = math.sqrt(sum(w * w for w in weights.values())) or 1
        top = sorted(weights.items(), key=lambda kv: -kv[1])[:DWA_TERMS]
        occs = [o for o in occ_by_dwa.get(r["DWA ID"], []) if o in imp.index]
        tied = []
        if len(occs) >= 3:   # skills only: knowledge tied this way is mostly the occupations' field, not the activity
            z = ((imp.loc[occs].mean() - mean_imp) / sd_imp).dropna().sort_values(ascending=False)
            tied = [[e, round(float(v), 2)] for e, v in z.items() if v >= 0.75 and e.startswith("skill:")][:3]
        dwas.append({"id": r["DWA ID"], "title": r["DWA Title"].rstrip("."), "key": sorted(title_words[r["DWA ID"]]),
                     "occupations": list(occ_by_dwa.get(r["DWA ID"], [])),
                     "terms": {t: round(w / norm, 4) for t, w in top}, "tied": tied})
    # Only words some activity is described by can match; the rest are left out of the line's weight too.
    vocab = {t for d in dwas for t in d["terms"]} | {t for d in dwas for t in d["key"]}
    idf = {t: v for t, v in idf.items() if t in vocab}
    occupations = {}
    for code, row in imp.iterrows():
        top = row.dropna().sort_values(ascending=False)
        occupations[code] = [[e, round(float(v), 2)] for e, v in top.items() if v >= 3.0][:20]
    return {"elements": elements, "dwas": dwas, "idf": {t: round(v, 3) for t, v in idf.items()}, "generic": generic,
            "occupations": occupations}


# ---- Reading a resume ----

def split_sections(text):
    """(section, line) for each non-empty line, the section set by the last heading seen
    ("other" before any)."""
    section, out = "other", []
    for raw in str(text or "").splitlines():
        line = raw.strip(" \t•·▪◦*-–—|")
        if not line:
            continue
        m = _HEADING.match(line)
        if m and len(line) <= 40:
            section = next(k for k, v in m.groupdict().items() if v)
            continue
        out.append((section, line))
    return out


CLAUSE = re.compile(r"\s*(?:[,;:]|\band\b|\bwhile\b|\bby\b)\s*", re.I)


def clauses(line):
    """The line, then its parts split at commas, "and", "while" and "by" (two words or more)."""
    parts = [p for p in CLAUSE.split(line) if len(p.split()) >= 2]
    return [line] + (parts if len(parts) > 1 else [])


def match_line(line, taxonomy, limit=2):
    """The best work activities across a line and its clauses: [(dwa, cosine)]."""
    best = {}
    for i, part in enumerate(clauses(line)):   # a clause needs two title words: one alone is too loose
        for dwa, score in match_activities(part, taxonomy, limit, solo=i == 0):
            if score > best.get(dwa["id"], (None, 0))[1]:
                best[dwa["id"]] = (dwa, score)
    return sorted(best.values(), key=lambda x: -x[1])[:limit + 1]


def match_activities(line, taxonomy, limit=2, solo=True):
    """The work activities a line describes: [(dwa, cosine)], best first."""
    idf, generic = taxonomy["idf"], set(taxonomy.get("generic", ()))
    c = Counter(t for t in words(line) if t in idf)
    if not c:
        return []
    weights = {t: (1 + math.log(v)) * idf[t] for t, v in c.items()}
    norm = math.sqrt(sum(w * w for w in weights.values())) or 1
    found = []
    for dwa in taxonomy["dwas"]:
        terms = dwa["terms"]
        shared = [t for t in weights if t in dwa["key"]]
        if not any(t not in generic for t in shared):
            continue
        score = sum(weights[t] / norm * terms[t] for t in weights if t in terms)
        # A distinctive word of the activity's own title, and another or a close match to its tasks.
        if (len(shared) >= MIN_SHARED_TERMS and score >= MIN_MATCH) or (solo and score >= SOLO_MATCH):
            found.append((dwa, score))
    return sorted(found, key=lambda x: -x[1])[:limit]


def extract(text, taxonomy, role_codes=(), major_codes=(), technologies=(), credentials=(), lightcast=None):
    """The skills profile: {skill id: {name, kind, score, level, evidence: [[section, line, weight]]}}.
    role_codes are O*NET codes of jobs held, major_codes those the major leads to;
    technologies and credentials are names already read from the resume."""
    names = {e["id"]: e for e in taxonomy["elements"]}
    profile = {}

    def add(sid, name, kind, weight, level, section=None, line=None):
        p = profile.setdefault(sid, {"id": sid, "name": name, "kind": kind, "score": 0.0, "level": level,
                                     "evidence": []})
        p["score"] += weight
        if level == "shown":
            p["level"] = "shown"
        if line:   # keep the three lines that count most
            ev = p["evidence"]
            hit = next((e for e in ev if e[1] == line), None)
            if hit:
                hit[2] = max(hit[2], weight)
            else:
                ev.append([section, line, weight])
            ev.sort(key=lambda e: -e[2])
            del ev[3:]

    lines = split_sections(text)
    for section, line in lines:
        weight = WEIGHTS["accomplishment"] if RESULT.search(line) or section == "accomplishments" else WEIGHTS["shown"]
        if section in ("skills", "certifications"):
            weight = WEIGHTS["listed"]       # named in a list, not shown in use
        if section == "education":
            weight = WEIGHTS["education"]
        for k, pattern in _KNOWLEDGE.items():
            if pattern.search(line):
                add(f"knowledge:{k}", k, "knowledge", weight, "shown", section, line)
        for pattern, skills, soft in _EVIDENCE:
            if not pattern.search(line):
                continue
            for s in skills:
                add(f"skill:{s}", s, "skill", weight, "shown", section, line)
            if soft:
                add(f"soft:{soft}", soft, "soft", weight, "shown", section, line)
        if section not in ("skills", "certifications") and len(line.split()) >= 4:
            for dwa, score in match_line(line, taxonomy):
                add(f"activity:{dwa['id']}", dwa["title"], "activity", weight * min(1.0, score * 2), "shown",
                    section, line)
                for eid, strength in dwa["tied"][:3]:
                    if eid in names:
                        add(eid, names[eid]["name"], names[eid]["kind"], 0.4 * weight * min(1.0, strength / 2),
                            "shown", section, line)
        if lightcast:
            for name, kind in lightcast_matches(line, lightcast):
                add(f"lightcast:{name}", name, "lightcast", weight, "shown", section, line)
    # What roles held and the major imply: for a major, only knowledge important in at least half its occupations.
    for codes, weight, share in ((role_codes, WEIGHTS["role"], 0), (major_codes, WEIGHTS["education"] * 0.5, 0.5)):
        seen, hits = Counter(), Counter()
        for code in codes:
            for eid, value in taxonomy["occupations"].get(code, []):
                if eid in names and value >= LIKELY and (not share or names[eid]["kind"] == "knowledge"):
                    seen[eid] = max(seen[eid], value)
                    hits[eid] += 1
        for eid, value in seen.items():
            if hits[eid] < share * len(codes):
                continue
            add(eid, names[eid]["name"], names[eid]["kind"], weight * (value - 2.5) / 2.5, "likely")
    for t in technologies:
        add(f"technology:{t}", t, "technology", WEIGHTS["shown"], "shown")
    for c in credentials:
        add(f"credential:{c}", c, "credential", WEIGHTS["shown"], "shown")
    return profile


def lightcast_matches(line, lightcast):
    """(skill name, type) for each Lightcast skill named in a line: runs of one to six words
    looked up by key (labor_jobs.lightcast.export_rows). lightcast is {key: row}."""
    from .lightcast import key
    found = key(line).split(" ")
    out = []
    for size in range(min(6, len(found)), 0, -1):
        for i in range(len(found) - size + 1):
            row = lightcast.get(" ".join(found[i:i + size]))
            if row and (row["n"], row["t"]) not in out:
                out.append((row["n"], row["t"]))
    return out


def gaps(profile, taxonomy, target_codes, top=10):
    """Skills and knowledge rated important (4 or more of 5) in target occupations that the
    profile doesn't show: [(name, kind, importance, how many targets)]."""
    names = {e["id"]: e for e in taxonomy["elements"]}
    found = defaultdict(list)
    for code in target_codes:
        for eid, value in taxonomy["occupations"].get(code, []):
            if value >= 4.0 and (eid not in profile or profile[eid]["level"] != "shown"):
                found[eid].append(value)
    rows = [(names[e]["name"], names[e]["kind"], round(sum(v) / len(v), 2), len(v)) for e, v in found.items()]
    return sorted(rows, key=lambda r: (-r[3], -r[2]))[:top]


# ---- Career recommendations from the skills profile ----

REC_WEIGHTS = {"skills": 0.55, "activities": 0.25, "technologies": 0.2}
EDUCATION_STEP = 0.75    # fit kept per level of schooling the job typically needs beyond the person's
BELOW_IMPORTANT = 2.5    # importance assumed where O*NET's export left an element out (rated under 3)


def _person_vector(profile):
    """Skill and knowledge strengths, 0 to 1: shown in use counts up to 1, likely ones 0.4."""
    vec = {}
    for p in profile.values():
        if p["kind"] in ("skill", "knowledge"):
            vec[p["id"]] = min(1.0, p["score"] / 2.5) if p["level"] == "shown" else 0.4
    return vec


def recommend(profile, taxonomy, occupations, top=10, education_level=None):
    """Occupations whose skills match the profile best. occupations: rows with onet_code,
    title and techs (';'-separated). Each result has fit (0-1), its three parts, the skills
    behind it and the important skills not yet shown.

    * skills: cosine between the person's skills and the occupation's importance ratings,
      each centered on the average occupation, so a match counts where the job needs a skill
      more than most jobs do. Scaled so the best occupation scores 1.
    * activities: the share of the person's work activities the occupation does.
    * technologies: the share of the person's technologies (up to 5) the occupation's postings name.

    With education_level (0 high school to 5 doctoral), fit is multiplied by 0.75 for each level
    of schooling the occupation typically needs (its edu) beyond it."""
    person = _person_vector(profile)
    if not person:
        return []
    imp = {code: dict(top_) for code, top_ in taxonomy["occupations"].items()}
    elements = {e["id"] for e in taxonomy["elements"]}
    mean = {e: sum(o.get(e, BELOW_IMPORTANT) for o in imp.values()) / len(imp) for e in elements}
    acts = {p["id"].split(":", 1)[1] for p in profile.values() if p["kind"] == "activity" and p["level"] == "shown"}
    does = defaultdict(set)
    for d in taxonomy["dwas"]:
        if d["id"] in acts:
            for code in d.get("occupations", []):
                does[code].add(d["title"])
    techs = {p["name"].lower() for p in profile.values() if p["kind"] == "technology"}
    pnorm = math.sqrt(sum(v * v for v in person.values()))
    rows = []
    for occ in occupations:
        code = occ["onet_code"]
        if code not in imp:
            continue
        centered = {e: imp[code].get(e, BELOW_IMPORTANT) - mean[e] for e in elements}
        cnorm = math.sqrt(sum(v * v for v in centered.values())) or 1
        parts = sorted(((person[e] * centered[e], e) for e in person), reverse=True)
        skills = sum(v for v, _ in parts) / (pnorm * cnorm)
        occ_techs = {t.strip().lower() for t in str(occ.get("techs") or "").split(";") if t.strip()}
        rows.append({"onet_code": code, "title": occ["title"], "skills_raw": skills,
                     "activities": len(does[code]) / len(acts) if acts else 0.0,
                     "technologies": min(1.0, len(techs & occ_techs) / min(5, len(techs))) if techs else 0.0,
                     "because": list(dict.fromkeys(e.split(":", 1)[1] for v, e in parts if v > 0))[:3],
                     "gap": max(0, round(float(occ["edu"])) - education_level)
                     if education_level is not None and occ.get("edu") is not None else 0,
                     "did": sorted(does[code])[:3], "tools": sorted(techs & occ_techs)[:4],
                     "to_build": [e.split(":", 1)[1] for e, v in sorted(imp[code].items(), key=lambda kv: -kv[1])
                                  if v >= 4.0 and e not in person][:3]})
    best = max((r["skills_raw"] for r in rows), default=0) or 1
    w = dict(REC_WEIGHTS)
    if not acts:
        w["activities"] = 0
    if not techs:
        w["technologies"] = 0
    total = sum(w.values())
    for r in rows:
        r["skills"] = max(0.0, r.pop("skills_raw") / best)
        r["fit"] = round((w["skills"] * r["skills"] + w["activities"] * r["activities"]
                          + w["technologies"] * r["technologies"]) / total * EDUCATION_STEP ** r["gap"], 3)
    return sorted(rows, key=lambda r: -r["fit"])[:top]


def export_rows(taxonomy):
    """The taxonomy and the reading rules as dataset rows for the dashboard, which runs extract()
    in the browser (resume.js), so a resume never leaves it. Row kinds: e skill or knowledge area,
    d work activity, o occupation, f term weights, g common title words, p evidence pattern,
    n knowledge words, h section heading, c settings."""
    index = {e["id"]: i for i, e in enumerate(taxonomy["elements"])}
    rows = [{"k": "e", "i": i, "n": e["name"], "t": e["kind"], "a": e["about"]} for i, e in enumerate(taxonomy["elements"])]
    rows += [{"k": "d", "i": d["id"], "n": d["title"], "w": " ".join(d["key"]),
              "v": " ".join(f"{t}:{w}" for t, w in d["terms"].items()),
              "x": " ".join(f"{index[e]}:{z}" for e, z in d["tied"] if e in index),
              "o": " ".join(d.get("occupations", []))} for d in taxonomy["dwas"]]
    rows += [{"k": "o", "o": code, "v": " ".join(f"{index[e]}:{v}" for e, v in top if e in index)}
             for code, top in taxonomy["occupations"].items()]
    rows.append({"k": "f", "v": " ".join(f"{t}:{w}" for t, w in sorted(taxonomy["idf"].items()))})
    rows.append({"k": "g", "v": " ".join(taxonomy["generic"])})
    rows += [{"k": "p", "p": p, "s": "|".join(skills), "f": soft or ""} for p, skills, soft in EVIDENCE]
    rows += [{"k": "n", "n": k, "p": v} for k, v in KNOWLEDGE_WORDS.items()]
    rows += [{"k": "h", "n": k, "p": v} for k, v in SECTION_HEADINGS.items()]
    rows.append({"k": "c", "result": RESULT.pattern, "min_match": MIN_MATCH, "min_shared": MIN_SHARED_TERMS,
                 "solo_match": SOLO_MATCH, "clause": CLAUSE.pattern, "likely": LIKELY, **{f"w_{k}": v for k, v in WEIGHTS.items()}})
    return rows


def main(argv=None):
    p = argparse.ArgumentParser(prog="labor_jobs.skill_profile", description=__doc__.split("\n\n")[0])
    p.add_argument("--resume", help="resume file (.pdf, .docx or .txt) to profile")
    p.add_argument("--export", help="write the taxonomy JSON for the dashboard here")
    p.add_argument("--cache", default="data/cache")
    p.add_argument("--onet-version", default="29_3")
    p.add_argument("--lightcast", help="Lightcast skills JSON from labor_jobs.lightcast, to also find its named skills")
    args = p.parse_args(argv)
    taxonomy = build_taxonomy(args.onet_version, args.cache, "labor-jobs/1.0")
    if args.export:
        Path(args.export).parent.mkdir(parents=True, exist_ok=True)
        Path(args.export).write_text(json.dumps(export_rows(taxonomy), separators=(",", ":")))
        print(f"{len(taxonomy['dwas'])} work activities, {len(taxonomy['elements'])} skills and knowledge areas "
              f"-> {args.export}")
    if args.resume:
        from .match import read_document
        lightcast = None
        if args.lightcast:
            lightcast = {r["k"]: r for r in json.loads(Path(args.lightcast).read_text())}
        profile = extract(read_document(args.resume), taxonomy, lightcast=lightcast)
        occupations = [{"onet_code": c, "title": c, "techs": ""} for c in taxonomy["occupations"]]
        for r in recommend(profile, taxonomy, occupations, top=5):
            print(f"  fit {r['fit']:.2f}  {r['onet_code']}  because {', '.join(r['because'])}")
        for kind in ("skill", "knowledge", "soft", "activity", "lightcast"):
            rows = sorted((v for v in profile.values() if v["kind"] == kind), key=lambda v: -v["score"])
            print(f"\n{kind.title()}:")
            for v in rows[:15]:
                ev = v["evidence"][0][1][:70] if v["evidence"] else "(from roles held)"
                print(f"  {v['score']:5.2f} {v['level']:6} {v['name']}  <- {ev}")


if __name__ == "__main__":
    main()
