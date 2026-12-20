"""Each member's terms in office, so the site can say who is serving now, who has
left, and who has yet to take office.

Source: the public-domain congress-legislators dataset (unitedstates project).
Its "current" file lists everyone now in Congress; the "historical" file lists
everyone who has left, with the real end date when someone died, resigned or
was appointed elsewhere partway through a term. Writes
data/build/members/terms.json, keyed by Bioguide ID:

  {"S001191": {"current": false, "roles": [
      {"chamber": "House", "state": "AZ", "district": 9, "party": "D",
       "start": "2013-01-03", "end": "2019-01-03"},
      {"chamber": "Senate", "state": "AZ", "party": "I",
       "start": "2019-01-03", "end": "2025-01-03"}]}}

Back-to-back terms in the same seat and party are merged into one role. The
site works out the status (serving, former, incoming) from these dates when it
is built, so a term that ends between data refreshes still reads correctly.

Usage: python pipeline/fetch_terms.py
"""
import json
from datetime import date

from common import BUILD, fetch_json, write_json

BASE = "https://unitedstates.github.io/congress-legislators/"
OUT = BUILD / "members" / "terms.json"
FIRST_YEAR = 1973  # the site covers Congress from 1973 on
PARTY = {"Democrat": "D", "Republican": "R", "Independent": "I"}


def days_between(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def roles(terms: list) -> list:
    out = []
    for t in terms:
        role = {
            "chamber": "Senate" if t["type"] == "sen" else "House",
            "state": t.get("state"),
            "district": t.get("district") if t["type"] == "rep" else None,
            "party": PARTY.get(t.get("party"), "Other"),
            "start": t["start"],
            "end": t["end"],
        }
        prev = out[-1] if out else None
        # A new Congress is sworn in a few days after the last one ends; treat that
        # short gap as unbroken service.
        if prev and days_between(prev["end"], role["start"]) <= 31 and all(
                prev[k] == role[k] for k in ("chamber", "state", "district", "party")):
            prev["end"] = role["end"]
        else:
            out.append(role)
    return [{k: v for k, v in r.items() if v is not None} for r in out]


def main() -> None:
    current = fetch_json(BASE + "legislators-current.json")
    historical = fetch_json(BASE + "legislators-historical.json")
    # A bad download (empty or truncated) must not wipe out the file we have.
    if len(current) < 500 or len(historical) < 10000:
        raise SystemExit(f"fetch_terms: only {len(current)} current and {len(historical)} past members "
                         "in the download, keeping the old file")
    since = f"{FIRST_YEAR}-01-01"
    # Keep the file small: everyone in Congress now, plus past members the site shows.
    index = BUILD / "members" / "index.json"
    shown = {m["bioguide"] for m in json.loads(index.read_text())} if index.exists() else None
    out = {}
    for is_current, people in ((False, historical), (True, current)):
        for p in people:
            bioguide = p.get("id", {}).get("bioguide")
            terms = p.get("terms") or []
            if not bioguide or not terms or terms[-1]["end"] < since:
                continue
            if not is_current and shown is not None and bioguide not in shown:
                continue
            out[bioguide] = {"current": is_current, "roles": roles(terms)}
    write_json(OUT, dict(sorted(out.items())))
    print(f"fetch_terms: {sum(r['current'] for r in out.values())} current members, "
          f"{len(out)} members in all")


if __name__ == "__main__":
    main()
