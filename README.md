# Current Law

**[usacurrentlaw.org](https://usacurrentlaw.org/)**

A plain-language guide to every US federal law since 1973: what it does, how each
member of the House and Senate voted, and which President signed it. Executive
orders are included too. The data refreshes automatically every two hours.

## What's on the site

- **Laws**: every public law from the 93rd Congress (1973) on, with a plain-language
  summary of how it affects people, the official CRS summary, a link to the full text,
  and the House and Senate roll calls member by member.
- **Party coloring**: each law is colored red or blue by which party supplied most of
  its yes votes, shaded by the margin. Laws with no yes votes from one party are badged,
  voice votes are gray, and each page shows which party controlled each chamber and
  colors the signing President by party. Everything else on the site uses neutral colors.
- **Executive orders** from 1994 on, with summaries.
- **In Congress**: every bill in the current Congress that isn't law yet, and where it stands.
- **Did not pass**: bills and motions that failed a recorded floor vote (2013 on).
- **Politicians**: every member's voting record, whether they're in office, former or
  incoming, and for current members their DC phone number, office and contact form.
- **Presidents**: the laws each President signed and the orders they issued.
- **Today in Washington, D.C.**: a few of the day's political headlines, from outlets
  across the spectrum.
- A **calendar** of when laws were signed and orders issued, with federal holidays;
  full-text **search**; an **AI assistant** that answers questions about federal and state law (with a daily spending cap); and an installable app version for phones and desktops.

## How it's built

| Part | Folder | What it does |
|---|---|---|
| Data pipeline | `pipeline/` | Python scripts that download laws, votes, bills, orders and member data, write AI summaries, and build JSON into `data/build/` |
| Data | `data/` | The built data the site reads (raw downloads in `data/raw/` are not committed) |
| Website | `site/` | [Astro](https://astro.build/) static site, with [Pagefind](https://pagefind.app/) search |
| Worker | `worker/` | Cloudflare Worker for `/api/*`: the headline ticker and the chat assistant |
| Automation | `.github/workflows/` | The "Refresh data" job that runs the pipeline every two hours |

### Hosting

The site runs on Cloudflare Workers (configured in `wrangler.jsonc`). Every push to
`main` triggers a Cloudflare build (`npm run build`) and deploy, so a data refresh goes
live without any manual step. Pull requests get preview builds with the chat assistant
switched off.

The chat assistant's Anthropic key is a Cloudflare secret named `ANTHROPIC_API_KEY`,
set in the Cloudflare dashboard. `CHAT_DAILY_CAP_USD` in `wrangler.jsonc` caps its
daily spending.

### Run the site locally

Node 22.23 or newer.

```sh
cd site
npm ci
npm run dev        # http://localhost:4321
npm run build      # production build into site/dist, plus the search index
```

The site builds from what's already in `data/build/`, so you don't need to run the
pipeline first. `npx wrangler dev` from the repo root runs the worker and the built site together.

### Automatic data refresh

The "Refresh data" workflow runs `pipeline/refresh.sh` every two hours and pushes any
new data to `main`. It needs:

- the `CONGRESS_API_KEY` repository secret, and
- an Anthropic sign-in for summaries. It uses Workload Identity Federation (GitHub's
  OIDC token, no stored key) through the repository variables
  `ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID`,
  `ANTHROPIC_SERVICE_ACCOUNT_ID` and optionally `ANTHROPIC_WORKSPACE_ID`. If those
  aren't set it falls back to a `CURRENT_LAW_ANTHROPIC_KEY` secret.

If summaries fail, votes and laws are still pushed and the run is marked failed so it's
easy to spot.

### Summaries

Summaries are written with Claude: Opus for laws from 2023 on, all executive orders and
all new laws, and Haiku for laws from 1973 to 2022. Pending bills get an AI summary only
once they pass a chamber or get a recorded vote; the rest show the official CRS summary.

## Data sources

| What | Source | Key needed |
|---|---|---|
| Laws, bill details, official (CRS) summaries, text links | [Congress.gov API](https://api.congress.gov/) | Yes, `CONGRESS_API_KEY` ([free](https://api.data.gov/signup/)) |
| Every House and Senate roll-call vote, by member | [Voteview](https://voteview.com/data) | No |
| Public laws and bill status, 2013 onward (fallback, used when the Congress.gov API is down) | [GovInfo bulk data](https://www.govinfo.gov/bulkdata) | No |
| Current members' DC phone numbers, offices, websites and contact forms | [congress-legislators](https://github.com/unitedstates/congress-legislators) (public domain) | No |
| Executive orders (1994 onward) | [Federal Register API](https://www.federalregister.gov/developers/documentation/api/v1) | No |

## Pipeline

Python 3.10+. Fetching and building use only the standard library; summaries need
`pip install -r pipeline/requirements.txt`.

```sh
python pipeline/fetch_votes.py 118 118          # roll-call votes for one Congress
python pipeline/fetch_laws.py 118 118           # laws for one Congress (needs the key)
python pipeline/fetch_laws_govinfo.py 118 118   # same, from GovInfo (2013 onward, no key)
python pipeline/fetch_executive_orders.py       # all executive orders
python pipeline/summarize.py --congress 118     # plain-language summaries (needs CURRENT_LAW_ANTHROPIC_KEY)
python pipeline/build.py 118 118                # join into data/build/
python pipeline/fetch_recent_votes.py           # House/Senate votes too new for Voteview (today's votes)
python pipeline/build_failed.py                 # bills and motions that failed a floor vote -> data/build/failed/
python pipeline/summarize.py --failed           # plain-language summaries of those
python pipeline/fetch_bills.py                  # status of every bill in the current Congress (GovInfo, no key)
python pipeline/fetch_contacts.py               # DC phone, office and contact form for current members
python pipeline/fetch_terms.py                  # each member's terms: in office, former, or incoming
python pipeline/build_bills.py                  # bills not yet law -> data/build/bills/
python pipeline/summarize.py --bills --congress 119  # summaries of pending bills that passed a chamber
```

`pipeline/refresh.sh` runs all of the above for the current Congress only (see
[Automatic data refresh](#automatic-data-refresh)).

Leave off the Congress numbers to process everything from the 93rd Congress (1973) to today.
Downloads are cached in `data/raw/` (not committed), so reruns only fetch what's new.

## How votes are matched to laws

Each law is matched to the last deciding roll call in each chamber (final passage,
passing under suspension, agreeing to a conference report, concurring in the other
chamber's changes, or overriding a veto). Amendment, cloture and procedural votes are
left out. Many laws pass by voice vote or unanimous consent, which records no
individual votes; those laws are marked `recorded_vote: false` and the site says so.

## Bills that didn't pass

`build_failed.py` lists every bill, resolution or motion (2013 onward) that got a recorded
floor vote and failed: voted down, blocked in the Senate (cloture, motion to proceed or
discharge rejected), shelved by the House (a motion to table or refer passed), a veto that
stood, or an impeachment acquittal. Amendments, motions to recommit and other procedural
votes are left out. Each measure is colored by the party that supplied most of the votes
for it on its last failed vote. On a motion to table or refer, "for it" means voting no.

## Bills in Congress now

`fetch_bills.py` downloads GovInfo's daily bill status zips (bills and joint resolutions
only; simple and concurrent resolutions can't become law) plus any record updated since,
and `build_bills.py` writes every bill that isn't law yet, with where it stands
(in committee, out of committee, passed one chamber, passed both, sent to the President),
sponsor and cosponsors by party, the Library of Congress action history, and any
passage, cloture or motion-to-proceed roll calls. Only the current Congress is kept:
unpassed bills die when a Congress ends. To keep costs down, AI summaries are written
only for bills that passed at least one chamber or got a recorded vote (about 1,000 a
Congress, out of ~17,000); the rest show the official CRS summary.

Voteview usually lags by a day or more, so `fetch_recent_votes.py` fills the gap from the
Congress.gov API (House) and senate.gov XML (Senate).

## Known gaps

- Executive orders from 1973 to 1993 are not in the Federal Register API yet and need another source.
- When the House passes a Senate bill's contents as separate bills (as with the April 2024
  foreign aid package), the House vote is not linked automatically.
