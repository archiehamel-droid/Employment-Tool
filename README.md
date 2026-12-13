# labor_jobs

Combines US Department of Labor (Bureau of Labor Statistics) employment data with
LinkedIn job postings, so you can compare where jobs are advertised against where
people actually work, and what postings pay against what BLS says the job pays.

## Data sources

| Source | What it gives | How it's fetched |
|---|---|---|
| [BLS OEWS](https://www.bls.gov/oes/tables.htm) (May 2024 by default) | Employment and median/mean annual wage for ~830 occupations, nationally and by state | Flat files downloaded automatically and cached in `data/cache/` |
| [BLS LAUS](https://www.bls.gov/lau/) | Unemployment rate per state for the months the postings were listed (April 2024 for the Kaggle data), weighted by each state's postings per month | BLS public API v2 |
| [BLS Employment Projections](https://www.bls.gov/emp/) (2025–35) | Ten-year projected growth, annual openings and typical education for each occupation | `occupation.xlsx` downloaded automatically |
| [BLS JOLTS](https://www.bls.gov/jlt/) | Monthly job openings since 2001 for 17 industries and every state | BLS public API v2 (needs a free API key) |
| [DOL H-1B / LCA disclosure data](https://www.dol.gov/agencies/eta/foreign-labor/performance) (fiscal year 2024) | Offered wages for ~540,000 sponsored jobs, with the employer, job title and detailed O*NET code | Four quarterly files downloaded automatically (~335 MB, read once into a slim cache) |
| [BLS OEWS metro areas](https://www.bls.gov/oes/tables.htm) (May 2024) | Employment and wages by occupation for ~390 metropolitan areas | `oesm24ma.zip` downloaded automatically |
| [Census metro delineations](https://www.census.gov/geographies/reference-files/time-series/demo/metro-micro/delineation-files.html) (2023) | Which counties and principal cities make up each metro area | Downloaded automatically |
| [Adzuna API](https://developer.adzuna.com/) | Current US job postings with advertised salaries | Separate fetch command (needs a free key), see below |
| [USAJOBS](https://developer.usajobs.gov/) | Every federal job announcement, with its pay range (~20,000 a month) | `python -m labor_jobs.usajobs` (no key needed) |
| Company job boards on [Greenhouse](https://developers.greenhouse.io/job-board.html), [Lever](https://github.com/lever/postings-api) and [Ashby](https://developers.ashbyhq.com/) | Postings straight from employers, with full descriptions and usually pay ranges | `python -m labor_jobs.ats` (no key needed) |
| [DOL PERM disclosure data](https://www.dol.gov/agencies/eta/foreign-labor/performance) (fiscal year 2024) | Offered wages for ~100,000 employer-sponsored green-card jobs | Downloaded automatically |
| [Kaggle LinkedIn Job Postings](https://www.kaggle.com/datasets/arshkon/linkedin-job-postings) | ~124k US postings from 2023–24: title, company, location, salary | You download it once (see below) |
| [O*NET](https://www.onetcenter.org/database.html) | ~55k job titles, each mapped to an occupation code | Downloaded automatically |

### How the join works

BLS counts jobs by **SOC occupation code** (e.g. `15-1252 Software Developers`).
LinkedIn postings only have free-text titles ("Sr. Software Engineer - Payments").
The program normalizes each title (expands abbreviations like `Sr`/`RN`, drops seniority
words, strips suffixes after `-` or `,`) and looks it up in O*NET's occupation, alternate
and reported title lists. Matching runs in tiers:

1. **override**: the title is in `labor_jobs/title_overrides.csv`, a built-in list of
   corrections for common titles that O*NET files somewhere misleading. A `-` there means
   the title is too vague to match at all ("Operations Specialist").
2. **exact**: the normalized title is a known O*NET title. When a title is listed under
   several occupations, the program picks the one it appears under most often, then the
   one with the most BLS employment.
3. **employer**: the title is one that at least 3 employers used in H-1B filings, with one
   occupation code on at least 60% of them. Lawyers assign these codes because they set
   the minimum legal wage, which makes them a good source of real-world titles
   ("Director of Nursing", "Product Counsel", "Azure DevOps Engineer"). Internal codes
   like "JC60" are stripped first.
4. **keyword**: a few unambiguous patterns in long ad-style titles. For now this means
   truck-driver ads that mention CDL, Class A or OTR driving.
5. **technology**: one or more technology names followed by a role, such as "ServiceNow
   Developer", "Power BI Developer" or "Ruby on Rails Engineer". Technology names come from
   O*NET's list of 8,775 tools plus a few modern ones it lacks (Snowflake, Databricks).
   Developer and engineer map to Software Developers, administrator to Systems
   Administrators, architect to Computer Systems Engineers/Architects, and analyst,
   consultant or specialist to Computer Systems Analysts.
6. **partial**: dropping up to two leading words gives a known title
   ("Assistant Store Manager" becomes "Store Manager"), or dropping short trailing
   abbreviations does ("Occupational Therapist OT"). It never falls back to a lone
   generic word like "Manager".
7. **fuzzy** (off by default): similarity matching for typos.

### Niche and specialized occupations

Titles are matched to O*NET's 1,016 occupations, not just BLS's ~830. O*NET splits some
BLS occupations into specialized roles, such as Bioinformatics Scientists, Clinical Research
Coordinators, Validation Engineers, Penetration Testers and Blockchain Engineers. These keep
their own rows in `detailed_occupations.csv`. BLS employment, wages and projections
exist only for the broader BLS occupation, shown alongside.

O*NET also lists generic titles like "Sales Representative" under narrow specialized
occupations such as Solar Sales Representatives. To avoid sending generic titles there,
a title goes to a specialized occupation only when the BLS occupation's general code
doesn't list it, only one specialized occupation lists it, and the title shares a
distinctive word with the occupation's name.

Each occupation also gets:

- **Job Zone** (1–5): O*NET's rating of the preparation needed. 4 means considerable
  preparation (usually a bachelor's degree plus experience); 5 means extensive
  (often a graduate degree).
- **Top skills**: O*NET's five most important skills for it.
- **Hot technologies**: tools O*NET says employers often ask for in this occupation.
- **Technologies in postings**: the share of the occupation's postings whose description
  mentions each of O*NET's 172 "hot" technologies, such as "Python 78%, PyTorch 36%".
  Names are matched case-sensitively, and only in the forms used in postings ("AWS",
  "Power BI"). Product names that are also everyday words ("Word", "Access") only count
  with their vendor ("Microsoft Word"). Facebook and TikTok are skipped because they mostly
  appear as company social media links.

States are parsed from the posting's location (`Austin, TX`, `Texas, United States`) or its
FIPS code.

On the Kaggle data this maps 65% of postings to 828 distinct occupations, including
2,814 postings in specialized O*NET occupations. Hand spot-checks of random samples found
roughly 85–90% of exact matches, about 90% of employer-title matches, about 70% of partial
matches and about 85% of specialized matches to be the right occupation.

### Salaries and metro areas

- **H-1B offered wages** are summarized per occupation (filings, median offer, middle-50%
  range, share at the senior wage level, top sponsoring employers) in `occupations.csv`,
  `detailed_occupations.csv` and, by state, `state_occupations.csv`. They give salary
  figures for specialized roles BLS doesn't report, such as Financial Quantitative
  Analysts or Bioinformatics Scientists. They only cover visa-sponsored jobs, which lean
  towards tech, research, finance and medicine, and must be at least the local prevailing
  wage. Only the job, employer, worksite and wage columns are read. The file's contact
  names, emails and phone numbers are never loaded or written out.
- **Metro areas**: postings are placed in a metropolitan area by county (FIPS code, or the
  county name and state Adzuna gives), or else by matching "City, ST" to a metro's
  principal cities (74% of Kaggle postings). Each
  metro is compared with BLS employment and wages in `metros.csv`, and each metro and
  occupation pair in `metro_occupations.csv`.

### Combining postings sources

Pass several postings files together; each posting keeps its `source`:

```bash
python -m labor_jobs.usajobs --days 31 --out data/usajobs/2026-10.csv
python -m labor_jobs.ats --out data/ats/2026-10.csv
python -m labor_jobs --postings data/adzuna/2026-10.csv data/usajobs/2026-10.csv data/ats/2026-10.csv
```

The same job often appears in several places: on a company's board, then copied to Adzuna.
When postings in different sources share a title, company (ignoring "Inc.", "LLC" and so on),
state and city, only the copy from the most direct source is kept: company boards, then
USAJOBS, then Adzuna, then LinkedIn. The kept posting lists the others in `also_listed_on`,
and the report gives the number merged. Matching postings within one source are all kept,
since a company can have several identical openings.

The postings history records each posting under its own source. Trends compare months of
the same set of sources, so keep fetching the same sources each month.

**USAJOBS** (`labor_jobs.usajobs`) uses the historic announcements API, which needs no key
and lists every announcement opened in the last `--days` days with its pay range, agency,
locations and federal job series. Nearly every posting states pay. It has no descriptions,
so technology counts don't apply. An announcement listing many locations is saved once, at
its first US location.

**Company job boards** (`labor_jobs.ats`) reads the public job-board APIs of Greenhouse,
Lever and Ashby for the companies in `labor_jobs/ats_companies.csv` (113 boards to start,
including SpaceX, OpenAI, Databricks, Stripe and Palantir). Add a company with its platform,
board name (from its board address, e.g. `stripe` in `boards.greenhouse.io/stripe`) and
display name. Only US and unspecified-remote postings are kept. Pay comes from the board's
pay fields, or from a pay range in the description; amounts like "$100M raised" or a
"$75/month stipend" are ignored. These postings have full descriptions, so they work best
for technology counts and resume matching. They lean towards tech and growth companies.

**PERM green-card wages** are summarized next to H-1B wages (`perm_*` columns). The fiscal
2024 data comes in two files because the application form changed in 2023. New-form filings
have no occupation code, so they are matched by job title like postings are.

### Fresh postings from Adzuna

Register for a free key at https://developer.adzuna.com/, then fetch recent postings and
run the tool on them. Each run adds to the postings history, so after three months of
fetches the report starts showing rising and falling occupations. History is kept per
feed (`adzuna` or `linkedin`; set another name with `--history-feed`), and trends only
compare months from the same feed. Different job sites carry different mixes of jobs, so
mixing them would show the difference between sites rather than change over time.

Adzuna carries many gig-app recruitment ads ("Drive with DoorDash", "Shop, Deliver, Earn
Cash - Instacart"). These recruit independent contractors, whom BLS employment data
doesn't cover, so they are counted separately as gig ads instead of matched to an
occupation. Requests that hit a temporary Adzuna server error are retried, and a page that
keeps failing is skipped.

```bash
export ADZUNA_APP_ID=... ADZUNA_APP_KEY=...
python -m labor_jobs.adzuna --pages 200 --out data/adzuna/2026-10.csv
python -m labor_jobs --postings data/adzuna/2026-10.csv
```

`--append` adds to an existing month's file, skipping postings already in it. That lets a
month's fetch be spread over several days within Adzuna's daily request limit, using a
different `--seed` each time. Each page is one API call of up to 50 postings. By default the pages are a sample. They are
split across Adzuna's 30 job categories in proportion to how many postings each has, then
across states in proportion to their BLS employment, at random positions in each search's
results. Adzuna serves at most 99 pages per search, so a date-sorted search only reaches the
newest few thousand postings, mostly from whichever employers posted in the last few hours.
Sampling this way spreads postings across the whole `--max-days-old` window (31 days by
default). `--newest` takes the newest pages instead, `--seed` makes a sample repeatable, and
`--what "data scientist"` or `--where Texas` narrow the search. Sizing the categories costs
30 small calls per run. Adzuna estimates salaries
for postings that don't state one; those estimates are dropped. Adzuna descriptions are
short snippets, so technology counts from them undercount.

### Filling in under-covered jobs

Job boards lean toward tech, office and federal work, so everyday jobs such as teachers,
cooks, cashiers and bus drivers get far fewer postings than their share of employment.
`--fill` points the `--pages` searches at those jobs instead of sampling:

```bash
python -m labor_jobs.adzuna --fill output/combined-2026-10 --title-counts data/linkedin/postings.csv \
    --pages 400 --out data/adzuna/2026-10.csv --append
```

It reads the results folder's `occupations.csv`. For every occupation with at least 20,000
workers (BLS OEWS), it compares the postings found with the postings expected from its share
of employment. Searches go to the occupations with a shortfall, in proportion to how far
short each is (at most 10 per occupation per run). Each is a title-only search across the
US for one of the occupation's common titles from O*NET's sample of reported titles:
- **Which titles.** Titles are tried in order of how often they appear as posting titles in
  the `--title-counts` files (else those shown in My Next Move first).
- **Titles left out.** A title is dropped when this month's postings with it were matched to
  another occupation. O*NET lists "Sales Associate" for cashiers, but those postings count as
  retail salespersons, so searching it adds no cashiers.
- **Shared titles.** A generic title like "Teacher" is searched only for the furthest-short
  occupation that lists it.
- **Off-topic results.** Adzuna's default ranking sometimes puts unrelated ads first: a
  "Cashier" search led with warehouse jobs. When fewer than half the results carry the title,
  the page is fetched again sorted by date, which stays on the title.

- **Small occupations.** A small occupation's shortfall is too small to earn a share of the
  searches, so `--thin 10` (the default) first gives one search to every occupation with
  fewer than 10 postings and at least 5,000 workers. The rest go by shortfall. `--thin 0`
  turns this off.

Searches go through deeper pages of an occupation's best title before its later titles:
each later title counts as two pages deeper (up to page 20). That is why "Cashier" pages
5 to 8 come before "Store Clerk". Each search is logged next to the output file
(`2026-10.csv.fill-titles.txt`) as soon as it is done, so a run stopped by Adzuna's daily
limit loses nothing. Another `--fill --append` run with fresh results then searches new
titles and pages.

## Looking ahead

The program adds three forward-looking pieces:

1. **BLS ten-year outlook.** Each occupation gets BLS's projected employment growth
   and projected openings per year (from growth plus people retiring or changing jobs).
   These are BLS's own forecasts, joined on the occupation code.
2. **Job openings forecast.** Monthly JOLTS openings by industry and state are fitted
   with damped-trend exponential smoothing and forecast `--forecast-months` ahead (default 6),
   with an 80% range. The forecast is also re-run from 12 earlier starting points over the
   last two years and compared with what happened, against the "no change" baseline of
   assuming openings stay at their latest level. On the October 2026 data the model's
   6-month error was about 10.7% against 11.8% for no change. It beat the baseline for
   59% of industries and 82% of states. So treat the forecasts as rough guides. State
   data is published later than national data, so state forecasts start from an older month.
3. **Posting trends.** Every run adds its postings to `data/history/postings.sqlite`, once
   per job, under the month they were listed. Once 3 or more months each have at least 500
   postings, the report shows which occupations' share of postings is rising or falling.
   The Kaggle dataset covers a single month (April 2024), so this needs new postings files
   over time. Any CSV with `title` and `location` columns plus a date (`listed_time` in
   milliseconds, or `listed_date`, `posted_date` or `date`) works:

   ```bash
   python -m labor_jobs --postings exports/2026-10.csv
   python -m labor_jobs --postings exports/2026-09.csv exports/2026-10.csv
   ```

   Industries in JOLTS don't line up one-to-one with occupations, so the openings forecast
   is reported by industry and state, not by occupation.

### Skills in demand

`labor_jobs/skill_demand.py` ranks O*NET's skills, knowledge areas and technologies by demand.
The dashboard's Outlook tab, which is now the first tab, graphs the results:

- **Most jobs**: the job openings a year (BLS projections, 2025-35) in occupations where O*NET
  rates a skill important (3.5 or more of 5), as a share of all openings.
- **Fastest growing**: the projected growth of those occupations together, against 3.5% for
  all jobs. Only skills in at least 1% of openings are ranked (0.5% for technologies).
- **Technologies** use O*NET's two flags, both from job postings. "Hot" means employers name
  it often across all jobs. "In demand" means they name it often for a given occupation.
  Openings are counted in the occupations where a technology is in demand. After a monthly
  run, each technology also gets the share of that month's postings that name it.

Lightcast's free Open Skills API lists skills but has no demand counts (those come from its
paid data). O*NET's hot and in-demand flags are drawn from job-postings data.

```bash
python -m labor_jobs.skill_demand --outlook output/dashboard/occupation_outlook.json \
    --postings results/postings_with_soc.csv
```

### Outlook by industry or job

Industry shares use each job's national OEWS employment as the denominator. Educational
services and hospitals are split by ownership (the OEWS ownership file), so public schools
and hospitals, like the Postal Service, count as government, as JOLTS does.

The dashboard's Outlook tab views the outlook either way:

- **By industry**: pick any of the 16 JOLTS industries (or total nonfarm) to see its
  openings since 2023, the six-month forecast with its 80% range, and how the forecast
  did against assuming no change over the past two years (`jolts_series.json`).
- **By job**: search or pick any of the 831 occupations BLS projects to see its growth
  to 2035 against all jobs, openings a year, employment now and projected, median wage,
  typical education, related experience and training, and this month's postings and
  demand index, plus how its growth compares with related jobs
  (`occupation_outlook.json`, from `projections.read_outlook`). It also lists the industries that employ the most of the
  job (BLS OEWS industry-specific estimates by 3-digit NAICS industry, from
  `labor_jobs/industries.py`): each one's share of the job's wage and salary employment,
  the median wage it pays, and the expected six-month change in openings for its JOLTS
  industry, which links to that industry's chart (`occupation_industries.json`).

Clicking an occupation in the Occupations tab (the table or the specialized roles) opens
its outlook. The job view also lists the specific job
titles employers posted most for that occupation this month (`occupation_titles.json`, up
to 10 per occupation, posted at least twice). Titles are grouped when they differ only in
pay, ID numbers or schedule words; specialties and seniority stay separate. Each shows its postings and median posted salary, with the
occupation's specialized O*NET roles underneath. BLS projects growth only for whole
occupations, so a specific title shares its occupation's outlook.

The Outlook tab has one picker row: choose an industry or type a job (or click one
anywhere on the tab). Each view now has what the other had:
- **Industry.** Its JOLTS openings chart and forecast, plus the jobs it employs most (the
  occupations with the most workers there, with each job's growth, openings a year,
  median wage and postings).
- **Job.** Its ten-year outlook, plus an openings chart. BLS counts openings by industry,
  not job, so the chart follows the industries that employ the job, each weighted by its
  share of the job's employment, as an index with the latest month at 100, with the
  weighted forecast.

#### Leading signals

The industry view shows two monthly signals that can move before hiring does
(`labor_jobs/leading.py`, built with the dashboard data):
- **Indeed Hiring Lab's Job Postings Index** (free on GitHub): postings by occupational
  category, February 2020 = 100. An industry gets the average of the categories that
  mostly work in it (`INDEED_CATEGORIES`); wholesale trade and mining have none.
- **Census Business Formation Statistics:** business applications by NAICS sector.

Each signal is tested against the industry's JOLTS openings, month by month since 2021: its
change over 3 months against openings' change over the next 6. The test reports how often
they moved the same way (against chance) and whether predicting from the signal, with a
line fitted only on earlier months, beat assuming no change. In the first test (63 months
to September 2026), Indeed postings beat no change for total nonfarm (5.1% against 6.7%
average error) and for 7 industries, including manufacturing, construction, government
and professional services. Business applications didn't beat it anywhere. The page says
which is which, and where a signal has helped it shows the 6-month change in openings it
points to. Months overlap, so the test is a guide, not proof.

#### What research says

Each industry (and, in the job view, the industry employing the most of that job) has a
short summary of recent research on where its jobs are heading:
1. `python -m labor_jobs.research fetch` finds candidate papers on Crossref and Semantic
   Scholar (and OpenAlex with `OPENALEX_API_KEY`): 2019 on, with an abstract, naming the
   industry and work (jobs, employment, workforce...), US-focused for Crossref, ranked by
   citations with newer papers favored. Medical-workforce papers count only for health care.
2. Claude writes a few sentences per industry from those abstracts, citing 2 to 5 of them.
3. `python -m labor_jobs.research check` refuses any cited paper that isn't one of that
   industry's candidates, so sources can't be invented.

The summaries are context, not forecasts, and the page says so. An industry whose search
finds too little relevant research gets no note that month (in the first run: information,
wholesale trade and other services). In the job view, public schools and hospitals use the
education and health care notes, though their openings count as government. Semantic Scholar's free
tier is rate-limited; the fetch waits, skips a query it can't get, and resumes on a rerun.
`SEMANTIC_SCHOLAR_API_KEY` (free on request) speeds it up.

## Matching jobs to a resume or major

After a main run, `labor_jobs.match` finds the occupations and postings in its results that
fit a person:

```bash
python -m labor_jobs.match --major "Mechanical Engineering" --results output/adzuna-2026-10
python -m labor_jobs.match --resume resumes/jane.pdf --results output/adzuna-2026-10 --state TX
python -m labor_jobs.match --resume resumes/jane.docx --metro Austin --min-salary 80000
```

It writes `matches.md`, `matching_occupations.csv` and `matching_postings.csv` to
`<results>/matches` (or `--out`).

- **Major**: the major as typed ("CS", "BS in Nursing", "Biology") is matched to the
  federal list of college programs (CIP 2020), then to the occupations each program leads
  to, using the [NCES/BLS CIP–SOC crosswalk](https://nces.ed.gov/ipeds/cipcode/).
  Postsecondary teaching, listed for nearly every major, is left out.
- **Resume** (PDF, Word or text): the tool reads job titles the person has held (using the
  same title matching as postings), the technologies they list (O*NET's hot technologies),
  their highest degree and their major.
- **Fit score** (0–1) per occupation, from four signals, counting only the ones the person
  gave:
  - *title* (weight 3): a job title on the resume names the occupation; the first (latest)
    job counts fully, earlier ones a little less.
  - *duties* (3): the resume's wording against the occupation's O*NET description, task
    statements and alternate titles, by TF-IDF cosine, scaled so the closest occupation
    is 1. This finds the occupation when no title is recognized ("Associate, Patent
    Prosecution Group" reads like a lawyer; "Revenue Cycle Specialist" like a medical coder).
  - *major* (1): the major's program leads to the occupation, counting less when the
    program leads to more than six.
  - *skills* (1.5): technologies the occupation's postings ask for, rare ones counting more
    than ones nearly every occupation lists, like Excel.

  Occupations that usually need a higher degree than the person's count half (a
  certificate such as a CDL isn't a degree, so it doesn't count against). `--education`
  sets the degree when there's no resume; it defaults to a bachelor's. On 21 fictional
  resumes across fields, the top occupation is the expected one for all 21, and about 70%
  of the top five are in the expected field.
- **Postings** in the best-fitting occupations are ranked by fit plus how many of the
  posting's technologies the resume covers, and can be filtered with `--state`, `--metro`
  and `--min-salary`. The occupation table also lists technologies common in that
  occupation's postings that the resume doesn't mention.

### Choosing what to rank by

Occupations can be ranked by four things, each with a weight:

- **resume**: fit from job titles, duties, major, skills and credentials
- **personality**: fit from interest and personality test results
- **salary**: the occupation's BLS median wage (else the posted median, with 20+ salaries),
  ranked against all occupations
- **outlook**: BLS projected 10-year growth (60%) and yearly openings (40%), ranked

```bash
python -m labor_jobs.match --resume jane.docx --rank-by pay
python -m labor_jobs.match --resume jane.docx --rank-by "resume=60,salary=100,outlook=40"
python -m labor_jobs.match --resume jane.docx --ignore-requirements --sort-postings salary
```

Presets are `balanced`, `resume`, `personality`, `pay` and `outlook`; the default
(`resume=100,personality=40`) matches the ranking before these options existed. Salary and
outlook count in proportion to how well the person fits (fully from a fit of 0.4), so
ranking by pay favors well-paid jobs they could do; with no resume or tests, the ranking
is by pay or outlook alone. `--ignore-requirements` stops lowering occupations whose jobs
mostly need more education, experience or a license than the resume shows. The salary
weight also counts toward the order of postings, and `--sort-postings salary` lists the
highest advertised pay first. On the dashboard, the Opportunities optimizer (below) picks
the occupations instead.

### What employers ask for

Three sources say what employers screen for, and feed both the occupation fit and the
posting checks:

- **Posting text** (`labor_jobs/posting_requirements.py`): each posting's required and
  preferred licenses, certifications and clearances (RN license, CDL, CPA, bar admission,
  PMP, Security+, security clearance and about 40 more), and the soft skills it asks for
  (communication, attention to detail, teamwork...). Shares per occupation count only
  full descriptions: company job boards and USAJOBS, not Adzuna's 500-character snippets.
  For USAJOBS, `python -m labor_jobs.usajobs --add-text FILE` (or `--text` when
  fetching) adds each announcement's duties, qualifications, education requirements,
  conditions of employment and how applicants are evaluated, from the same keyless API.
- **BLS Occupational Requirements Survey (ORS)**: employers report each job's minimum
  education, required prior experience and licensing (about 250 occupations).
- **O*NET Education, Training, and Experience**: the share of workers saying each
  education level and amount of experience is needed to get hired, for every occupation.
  It fills in where ORS has no figures.

`detailed_occupations.csv` gains the education shares (`edu_0`–`edu_5`, high school or
less through doctoral), `exp_pct` and `exp_years`, `license_pct`, and the credentials and
soft skills most often asked for. Matching uses them:

- licenses and certifications on a resume count toward occupations whose postings
  require them, weighted by how specific they are (a bar admission far more than CPR)
- the degree adjustment scales with the share of jobs needing more education than the
  resume shows
- less experience than most jobs ask for, or lacking a license most jobs require (other
  than quick-to-get ones like a driver's license, CPR or food-safety card), lowers the fit,
  with the reason given
- each posting gets a credentials check, and postings that state no years are checked
  against the occupation's typical experience
- Big Five results are compared with the soft skills postings ask for as well as O*NET's
  work styles

### Interest and personality tests

Test results can add to a resume, or stand in for one:

```bash
python -m labor_jobs.match --tests results.pdf --results output/combined-2026-10
python -m labor_jobs.match --resume jane.docx --riasec SIA --big-five "O=70,C=85,E=30,A=60,N=40"
python -m labor_jobs.match --mbti INTJ --iq 118 --results output/combined-2026-10
```

`--tests` reads a results report (PDF, Word or text) and picks out whatever it finds.
Each kind of result counts by how well it predicts job fit:

- **Holland interests (RIASEC)**, scores or a code like "SIA": the main signal. They're
  correlated with O*NET's interest profile for each occupation (weight 2). The free
  [O*NET Interest Profiler](https://www.mynextmove.org/explore/ip) gives these scores.
- **Big Five** percentiles (or a 1–5 scale): compared with how much each job's O*NET work
  styles call for each trait (conscientiousness with dependability and attention to
  detail, for example), as a light signal (weight 1).
- **Myers-Briggs**: types predict job fit poorly and have no official link to occupations,
  so a type only becomes rough interest scores, from the direction of published
  MBTI–RIASEC correlations, and counts little (weight 0.75). It's ignored when interest
  scores are given.
- **IQ**: shown next to each occupation's reasoning demand (the quartile of its O*NET
  reasoning-ability levels). It never changes the ranking: one number says little about
  which field suits someone, and screening on it raises fairness concerns.

The dashboard's Profile tab has the same inputs. It also has an 18-question interest
quiz for people who haven't taken a test, which is a rough sketch, not a validated test.

#### Thinking strengths and work values

Two more inputs, from the dashboard's Profile tab or the command line:
- **Thinking strengths and weaknesses** (`--strengths "verbal=strength,numbers=weakness"`):
  a person's own rating of seven areas against how heavily each occupation relies on the
  matching O*NET abilities (`ABILITY_AREAS`, ranked across occupations). The areas are
  verbal, numbers, reasoning, spatial, memory, attention and physical. Leaning on a
  strength raises the fit and leaning on a weaker area lowers it. Both are named in "why"
  when the job is in the top quarter for that area.
- **Work values** (`--values "relationships=very,recognition=less"`): very, some or less
  important for each of O*NET's six work values. These are achievement, independence,
  recognition, relationships, support and working conditions. They are compared with how
  much each occupation offers them.

Abilities relate more to doing a job well and values more to enjoying it. Both count
moderately (weight 1, against 2 for interests) within the interests-and-personality part
of the ranking. Occupations O*NET hasn't rated yet, such as Software Developers 15-1252,
take the average of the occupations in their broad SOC group (`fill_from_related`).

#### The Profile tab

The dashboard's Profile tab collects interests (test scores, a code or an 18-question
quiz), Big Five personality (scores or the Ten-Item Personality Inventory, turned into
percentiles with its published norms), thinking strengths and work values (rated directly
or through an 18-question quiz, three statements per value drawn from the work needs
O*NET's values group; a value's average answer sets it as very, somewhat or less important). It turns them
into a general career profile:
- your highlights in words
- the career areas (SOC major groups) whose best-fitting occupations fit you most
- three lists: jobs you may find satisfying (interests and values), jobs that play to your
  strengths (abilities and work styles), and the best of both
- "worth weighing": satisfying jobs that lean on areas you rated weaker

The same answers feed the Career recommendations tab, which names strengths used and weaker areas
relied on in each occupation's reasons. Answers stay in the browser, and are remembered
there between visits.

### Skills profile

`labor_jobs/skill_profile.py` turns a resume into a skills profile in O*NET's terms, with
the resume lines behind each skill:

```bash
python -m labor_jobs.skill_profile --resume resume.pdf
python -m labor_jobs.skill_profile --resume resume.pdf --lightcast output/dashboard/lightcast_skills.json
```

- **Sections.** Lines are tagged by the heading above them (Experience, Education,
  Accomplishments, Projects, Skills, Certifications, Leadership, Summary). Lines with a
  measured result (a percentage, a dollar amount, a count) and accomplishment lines count
  1.5 times; a skills list counts 0.6, because naming a skill is weaker than showing it.
- **Work activities.** Each line, and each clause of it, is compared with O*NET's 2,087
  detailed work activities, each described by its title and the tasks linked to it
  (TF-IDF). A match needs two words of the activity's title, or one distinctive one and a
  close match overall. A clause, being short, always needs two. An activity also counts
  toward the skills rated well above average in the occupations that do it.
- **Responsibilities.** Action phrases map to O*NET's 35 skills and to soft skills, for
  example:
  - "Led a team" maps to management of personnel resources and leadership.
  - "Trained new hires" or "precepted" maps to instructing.
  - "Prepared the budget" maps to management of financial resources.
- **Education and knowledge.** Course, degree and work words map to O*NET's 33 knowledge
  areas.
- **Likely skills.** Skills rated 3.5 of 5 or higher in the jobs you've held are listed as
  "likely", kept apart from what the resume shows. So is knowledge rated that high in at
  least half the occupations your major leads to.
- **Gaps.** Skills and knowledge rated 4 or more in your best-fit occupations that the
  resume doesn't show.

The dashboard runs the same code in the browser (resume.js) on its own Skills tab, from
`skill_taxonomy.json`. The resume is entered on the Profile tab (the Skills tab's box
mirrors it), and every tab reads that one resume. The Career recommendations tab opens with a skills
summary that gathers everything in one list: the skills, knowledge, soft skills,
technologies, credentials and work activities the resume shows, the skills its jobs and
degree imply, the background (jobs, degree, major, years), and the Profile tab's interests,
strengths, values and personality. A button copies the summary as text. `skill_taxonomy.json` holds the taxonomy and the reading
rules (patterns and thresholds), so the Python and browser versions give identical scores.

**Career recommendations.** `recommend()` ranks occupations by how well the skills profile
fits them. Fit runs from 0 to 1 and has three parts:

- **Skills (55%).** The cosine between the person's skills and knowledge and the occupation's
  O*NET importance ratings. Both are centered on the average occupation, so a match counts
  where the job needs a skill more than most jobs do. A skill shown in use counts up to 1; a
  likely one counts 0.4.
- **Work done (25%).** The share of the person's matched work activities the occupation does.
- **Tools (20%).** The share of the person's technologies, up to 5, that its postings name.

Each level of schooling the occupation typically needs beyond the resume's keeps 0.75 of the
fit. The Career recommendations tab shows the top ten under the skills summary, with the skills, work and
tools behind each, the skills to build, pay and growth. It runs on skills alone; demand,
hiring difficulty and pay count in the Opportunities optimizer.

**Opportunities optimizer.** `labor_jobs/opportunity.py` ranks occupations as opportunities
by four criteria, each from 0 to 1 and each a percentile across all occupations:

- **Demand**: projected openings a year (50%), growth to 2035 (30%) and this month's
  postings (20%).
- **Scarcity**: how hard employers find it to hire, from openings per worker (50%) and
  postings relative to the occupation's size (50%).
- **Compensation**: the BLS median wage.
- **Accessibility**: the career-recommendation fit scaled so the best is 1. It keeps 0.75
  per level of schooling the job typically needs beyond the resume's, 0.9 per year of
  experience short of what most postings ask (up to 10 years), and 0.7 when most postings
  require a license the resume doesn't show. With no resume, it is schooling alone, assuming
  a bachelor's degree.

The score is a weighted geometric mean, `exp(Σ wᵢ·ln max(xᵢ, 0.02) / Σ wᵢ)`, so one strength
can't hide a near-zero: a well-paid job no one is hiring for, or a booming one out of reach,
scores low. Constraints drop jobs below a minimum accessibility (0.35 by default) or a
minimum salary. Each remaining job is checked for Pareto efficiency: it is marked
**No trade-off** when no other job beats it on all four criteria at once, so it is an
efficient choice for any weights. By default the list keeps at most 3 jobs from one
2-digit SOC group, so it shows a mix of fields. The dashboard's Career recommendations tab has the
optimizer under the career recommendations, with weight sliders and presets (balanced,
easiest to get, best paid, most in demand, hardest to fill).

**Real jobs.** `optimize_postings()` ranks individual postings the same way, and it is what
the dashboard's optimizer lists. It takes the postings in the 40 best-scoring occupations
that pass the constraints, checks each against the resume, and scores it on:

- **Demand** and **scarcity**: its occupation's.
- **Compensation**: the posting's advertised salary, or the occupation's median wage when
  it states none, as a percentile among those postings.
- **Accessibility**: its occupation's, times 1 for a strong match with the posting's stated
  requirements, 0.8 for a partial match and 0.5 for a stretch, times 0.8 + 0.2 x the share
  of the posting's listed skills the person has (0.9 when it lists none).

The same constraints (plus the chosen state), geometric-mean score and Pareto front follow.
Duplicate postings (same title and employer) count once, and the list of 20 keeps at most
3 postings per occupation and 2 per employer. The JavaScript gives the same ranking as the
Python.

The optimizer also chooses which postings the Career recommendations tab lists. Each occupation group
(such as Computer and mathematical) shows postings in the ranked occupations it holds,
and the groups appear in order of their best-ranked occupation. Within a group, postings
are ordered by the occupation's optimizer score plus its accessibility, how well the
posting's title matches the resume, the share of its skills the resume has, and its
rating; pay adds to that in proportion to the pay weight.
Each of these cards is titled "Job recommendations", with its occupation group beneath.

On the dashboard, "What the page found" also takes skills the reader adds by hand (comma
separated). They are kept in that browser only and read as a Skills section appended to
the resume, so they count wherever the resume's skills do; the skills summary lists all of
them, including any that match no known skill.

**Lightcast Open Skills** (optional) adds about 33,000 named skills: specialized skills,
common skills and certifications. Access is free for non-commercial use, but you need a
client id and secret from https://lightcast.io/open-skills/access. With them set as
environment variables, run:

```bash
LIGHTCAST_CLIENT_ID=... LIGHTCAST_CLIENT_SECRET=... python -m labor_jobs.lightcast
```

This writes `output/dashboard/lightcast_skills.json`. Add it to the dashboard as the
`lightcast_skills` dataset and the page matches its skills too. Wherever Lightcast skills
appear, the page credits Lightcast Open Skills and links to the Lightcast Open Terms, as the
terms require. The API allows 5 requests a second, and one request fetches the whole list.

### Checking a resume against specific postings

With `--resume`, each posting in the best-fitting occupations is checked against the
requirements it states:

| Check | Posting side | Resume side |
|---|---|---|
| Skills | Technologies its description names | Technologies on the resume |
| Experience | Years it asks for ("5+ years of experience"), or what its title implies (Senior about 5, Staff or Director about 8, Entry level or Intern 0) | Years covered by the job date ranges, overlaps counted once and schooling left out |
| Education | The degree it requires, noting "or equivalent experience"; if it states none, the occupation's typical entry education | Highest degree on the resume |
| Occupation | — | The occupation fit score |

Each check is meets, close, short or not stated. A posting whose stated checks all meet
(at least two of them) is a **Strong match**; two or more shortfalls (or a shortfall with nothing
met) is a **Stretch**; anything else is a **Partial match**. The report lists the postings
by rating with what each asks for, and the technologies most often missing from the
resume among strong and partial matches.

This is a checklist of stated requirements, **not a prediction of being hired**. No data
here records who was hired for which job, so a probability would be invented; and
employers weigh things neither a resume nor a posting shows. Requirements are read from
the text, so they're found only when written in the usual ways: years of experience for
about half to two-thirds of company-board postings and a quarter of LinkedIn postings, and
rarely for Adzuna (short snippets) or USAJOBS (no descriptions). Preferred qualifications
are ignored, and where a posting offers alternatives ("a bachelor's and 5 years, or 8
years"), the lower path counts.

The resume is read in memory only. The outputs list what was found in it (titles,
technologies, degree, major), never its text. A `resumes/` folder in the project is
ignored by git, so resumes kept there can't be committed by accident. Adzuna descriptions
are short snippets, so skill matches on Adzuna postings are sparse. The Kaggle
LinkedIn postings have full descriptions.

## Dashboard

The Job Market Monitor dashboard shows a run's results in tabs: Outlook (with skills in
demand), Profile (resume, tests and quizzes), Skills, Career recommendations and Occupations. To build its data files from a run's output folder:

```
python -m labor_jobs.dashboard --results output/combined-2026-10 --out output/dashboard
```

This writes JSON files (one array of rows each) to `output/dashboard`. The summary
tables feed the Outlook and Occupations tabs. The Career recommendations tab gets these files:

- postings split into one file per occupation group (`postings_11.json` to
  `postings_55.json`), so the page only downloads the groups that fit a resume
- occupation profiles (`fit_occupations.json`)
- the job-title index (`title_index.json`)
- technology names (`tech_aliases.json`)
- college programs (`majors.json`)

To refresh the dashboard, rebuild these files after a new run and replace its datasets
with them.

### Monthly refresh

One command fetches a month's postings from every source and rebuilds the results and the
dashboard data:

```bash
export ADZUNA_APP_ID=... ADZUNA_APP_KEY=... BLS_API_KEY=... BLS_CONTACT_EMAIL=...
python -m labor_jobs.refresh                  # last month; or --month 2026-11
```

It runs these steps in order:
1. USAJOBS (last 31 days, with announcement text)
2. the company job boards
3. an Adzuna sample (`--sample-pages`, default 300)
4. the main run
5. `--fill` for under-covered occupations (`--fill-pages`, default 400)
6. the newest Adzuna pages for states with fewer than 300 postings
7. the main run again
8. `labor_jobs.dashboard`

A step whose output file is already there is skipped, so a run that stopped part way can
simply be started again (`--force` redoes everything). Without the Adzuna keys, the Adzuna
steps are skipped and the rest still runs. What each step did goes to
`output/refresh-<month>.json`. A full run makes roughly 800 to 1,000 Adzuna calls and takes
a few hours, most of it fetching USAJOBS announcement text (`--no-text` skips that). The
page header's month comes from the data (the `month` row of `summary.json`), so it moves with
each refresh.

After the uploads, `python -m labor_jobs.publish` prepares the dashboard's dataset updates.
Give it the uploaded file links, the datasets' saved documents and their versions. It
points each dataset at its new file and moves the month named in its description ("October
2026" to "November 2026"). A scheduled task runs the refresh and the publish early each
month.

The Career recommendations tab runs the same matching as `--resume`, ported to JavaScript, all
inside the reader's browser. A resume pasted or opened there (Word `.docx` or plain text)
is never uploaded or saved. PDFs can't be read in the page; paste their text instead.

### Daily Adzuna collection

Between monthly refreshes, a scheduled job collects Adzuna postings every day except the
3rd (the refresh's day):

```bash
python -m labor_jobs.daily fetch --fill-inputs fill_inputs.json --out data/adzuna/daily/2026-11-12.csv
```

Each run takes postings listed in the last 2 days, so the days add mostly new postings:
- **Sample:** 150 pages spread across job categories and states.
- **Fill searches:** 100 searches for under-covered occupations. Up to 40 go to thin
  occupations, a different set each day; the rest go by shortfall, such as cashiers.

That is about 300 calls a day, well inside what Adzuna's free key has allowed in use.
Adzuna shows each account's limits in the account itself, and a refusal just ends that
day's run with what it already fetched.

The search plan (`fill_inputs.json`) comes from the last monthly results, so a daily run
needs no BLS or O*NET downloads. `python -m labor_jobs.daily export` writes it, and the
refresh does so after each run.

Each day's file goes to the dashboard's private file store, not the repository: the repo
is public, and Adzuna's terms don't allow redistributing its data. The dashboard's
database lists the files (`pipeline/state/adzuna_days`). The monthly refresh merges that
month's days into `data/adzuna/<month>.csv` with `python -m labor_jobs.daily combine`,
dropping repeats of the same posting, before its own Adzuna steps. It then removes the
day files.

Under Adzuna's terms, published results credit "The Adzuna API" with a link to Adzuna (the
page header's first line does). Each Adzuna ad listed in the Career recommendations tab carries an "Adzuna"
label, at least 116 x 23 pixels, linked to Adzuna. The postings files record each posting's
source (`v`) for this; the page also recognizes Adzuna's links.

## Setup

```bash
pip install -r requirements.txt

# Get the postings (about 170 MB zipped; extract postings.csv)
curl -L -o linkedin.zip https://www.kaggle.com/api/v1/datasets/download/arshkon/linkedin-job-postings
unzip linkedin.zip postings.csv -d data/linkedin
```

## Run

```bash
python -m labor_jobs --postings data/linkedin/postings.csv --contact-email you@example.com
```

`bls.gov` rejects anonymous downloads, so give it a contact email (or set
`BLS_CONTACT_EMAIL`). If downloads are still blocked, download the files in a browser
and point at them:

```bash
python -m labor_jobs --postings data/linkedin/postings.csv \
  --oews-state-file oesm24st.zip --oews-national-file oesm24nat.zip \
  --onet-dir db_29_3_text/
```

Useful options (`python -m labor_jobs --help` lists them all):

- `--oews-year 2025` uses newer BLS estimates. The default 2024 matches the posting dates.
- `--onet-version 30_0` uses a newer O*NET title list.
- `--bls-api-key KEY` (or `BLS_API_KEY`) raises API limits; [register free](https://data.bls.gov/registrationEngine/).
  Without a key, BLS allows 25 requests a day per IP address. On shared cloud networks that
  limit is often already used up.
- `--skip-unemployment`, `--skip-jolts` and `--skip-projections` leave those parts out.
- `--perm-year 2025` or `--perm-files` pick other PERM data, and `--skip-perm` leaves it out.
- `--h1b-year 2025` uses a different fiscal year of H-1B filings. `--h1b-files` uses local
  copies, and `--skip-h1b` leaves them out.
- `--skip-metros` leaves out the metro-area comparison. `--oews-metro-file` uses a local copy.
- `--skip-posting-skills` skips scanning descriptions for technologies, which saves about
  a minute on the full Kaggle file.
- `--forecast-months 12` forecasts further ahead. Accuracy drops the further out you go.
- `--jolts-start-year 2010` fits the forecast on less history.
- `--history other.sqlite` keeps postings history in a different file. `--no-history` turns history off.
- `--title-map fixes.csv` takes a CSV with `title,soc_code` columns, applied on top of the
  built-in corrections. Use `-` as the code to leave a title unmatched.
- `--fuzzy-cutoff 95` turns on fuzzy matching for typos. Spot checks found about half its
  matches wrong, which is why it's off by default.
- `--min-salary-samples 20` sets how many salaried postings an occupation needs before
  its salary gap is reported.

## Output (`output/`)

| File | Contents |
|---|---|
| `report.md` | Coverage stats, top occupations, over/under-represented occupations, salary gaps, states |
| `occupations.csv` | Per SOC code: postings, BLS employment, share of each, **demand index**, posted vs BLS median salary, BLS projected growth and annual openings |
| `state_occupations.csv` | Same, per state × occupation, plus postings per 1,000 employed |
| `states.csv` | Per state: postings, BLS total employment, postings per 1,000 employed, unemployment rate, latest JOLTS openings and forecast |
| `postings_with_soc.csv` | Every posting with its state, annual salary, O*NET and SOC codes, match method/score, and technologies mentioned |
| `detailed_occupations.csv` | Per O*NET occupation, including specialized ones: postings, posted salary, Job Zone, top skills, O*NET hot technologies, technologies mentioned in postings, plus BLS figures for the parent occupation |
| `metros.csv` | Per metro area: postings, BLS employment, postings per 1,000 employed, posted vs BLS median wage |
| `metro_occupations.csv` | Per metro and occupation: postings, posted salary, BLS metro employment and median wage |
| `unmatched_titles.csv` | Most common titles that couldn't be mapped. Use these to build a `--title-map` |
| `coverage.json` | Counts at each step of the join |
| `jolts_forecast.csv` | Every industry and state openings forecast, month by month, with 80% ranges |
| `jolts_backtest.csv` | Accuracy check: forecast error vs the no-change baseline, per series and months ahead |
| `posting_trends.csv` | Rising and falling occupations, once 3+ months of postings are recorded |

**Demand index** = (occupation's share of postings) ÷ (occupation's share of national
employment). Above 1 means the occupation shows up in LinkedIn postings more than its
share of the workforce would predict.

## Caveats

- LinkedIn over-represents professional and tech roles. Many retail, food-service and
  trades jobs are posted elsewhere, so a low demand index doesn't mean low demand.
- Only 29% of postings list a salary. Salary gaps need at least `--min-salary-samples` (default 20).
- BLS top-codes very high wages (shown as `#`). These become blank.
- Title matching is imperfect. Before relying on a specific occupation's numbers, check
  which titles were mapped to it in `postings_with_soc.csv`.

## Tests

```bash
pip install pytest
python -m pytest
```
