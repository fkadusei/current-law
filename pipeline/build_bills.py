"""Build the bills still pending in the current Congress.

Reads the GovInfo bill status records from fetch_bills.py, plus the roll-call
votes already downloaded for the laws (Voteview and data/raw/recent), and writes:
  data/build/bills/<congress>/<id>.json   one file per bill, with every member's vote
  data/build/bills/index.json             lightweight list for the site

Bills that became law are left out (they're under Laws). When a new Congress
starts, every bill from the old one is gone too, because unpassed bills die
when a Congress ends.

Usage: python pipeline/build_bills.py [congress]
"""
import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET
import zipfile

from build import FINAL_QUESTIONS, NOT_FINAL, load_summary, party_color, tally, chamber_control
from build_failed import BILL_TYPES, LABEL, load_congress, split_bill
from common import BUILD, RAW, current_congress

TYPES = ("hr", "s", "hjres", "sjres")

# Furthest step a bill has reached, in order. Library of Congress action codes:
# https://www.congress.gov/help/field-values/action-codes
STAGES = [
    ("introduced", "In committee"),
    ("reported", "Out of committee"),
    ("passed_one", "Passed one chamber"),  # label filled in with the chamber below
    ("passed_both", "Passed both chambers"),
    ("to_president", "Sent to the President"),
    ("vetoed", "Vetoed"),
]
STAGE_RANK = {k: i for i, (k, _) in enumerate(STAGES)}
REPORTED = {"5000", "1010", "14000", "14500", "14900"}
PASSED_HOUSE, PASSED_SENATE = "8000", "17000"
FAILED_HOUSE, FAILED_SENATE = "9000", "18000"
PRESENTED, VETOED, OVERRIDE_FAILED = "28000", "31000", {"33000", "34000"}
BECAME_LAW = "36000"
RESOLVING = {"19500", "20500", "20800", "21000"}  # resolving differences between the chambers
# Roll calls worth showing on a pending bill: passage votes, plus the Senate
# votes to end debate or take the bill up, which is where most stall.
GATE = re.compile(r"cloture|motion to proceed|discharge", re.I)


def pick(chamber: str, question: str, result: str, bill: str) -> str | None:
    if not split_bill(bill):
        return None
    q = question.strip()
    if FINAL_QUESTIONS.search(q) and not NOT_FINAL.search(q):
        return "passage"
    if GATE.search(q) and not re.search(r"amendment|nomination|conference", q, re.I):
        return "cloture" if re.search(r"cloture", q, re.I) else "proceed"
    return None


def bill_records(congress: int):
    """Yield the parsed <bill> element of every record: daily zip, then newer updates."""
    base = RAW / "billstatus" / str(congress)
    updates = {p.name: p for p in (base / "updates").glob("*.xml")} if (base / "updates").exists() else {}
    for btype in TYPES:
        zpath = base / f"{btype}.zip"
        if not zpath.exists():
            continue
        with zipfile.ZipFile(zpath) as z:
            for name in z.namelist():
                if not name.endswith(".xml"):
                    continue
                data = updates.pop(name).read_bytes() if name in updates else z.read(name)
                yield ET.fromstring(data).find("bill")
    for path in updates.values():  # brand-new bills not in the zip yet
        yield ET.parse(path).getroot().find("bill")


def write_compact(path, obj) -> None:
    """No indentation: there are thousands of these files and they are only read by the site build."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")


def text(el, path):
    v = el.findtext(path)
    return v.strip() if v else None


def person(el) -> dict | None:
    if el is None:
        return None
    return {"name": text(el, "fullName"), "first": text(el, "firstName"), "last": text(el, "lastName"),
            "party": text(el, "party"), "state": text(el, "state"), "district": text(el, "district"),
            "bioguide": text(el, "bioguideId")}


def short_title(bill) -> str | None:
    for t in bill.findall("titles/item"):
        if (t.findtext("titleType") or "").startswith("Short Title"):
            return text(t, "title")
    return None


def stage_of(actions: list[dict], origin: str) -> tuple[str, str, str | None]:
    codes = {}
    for a in actions:  # oldest first, so the latest date wins
        codes[a["code"]] = a["date"]
    house, senate = PASSED_HOUSE in codes, PASSED_SENATE in codes
    if VETOED in codes:
        return "vetoed", "Vetoed by the President", codes[VETOED]
    if PRESENTED in codes:
        return "to_president", "Sent to the President", codes[PRESENTED]
    if house and senate:
        # When the second chamber changed the bill, the first has to agree to the
        # same text before it can go to the President.
        last = max((a for a in actions if a["code"] in (PASSED_HOUSE, PASSED_SENATE)), key=lambda a: a["date"])
        later = [a for a in actions if a["date"] >= last["date"] and a["code"] in RESOLVING]
        if re.search(r"with an amendment", last["text"] or "", re.I) and not later:
            return "passed_both", "Passed both chambers in different versions", last["date"]
        return "passed_both", "Passed both chambers", last["date"]
    if house:
        return "passed_one", "Passed the House", codes[PASSED_HOUSE]
    if senate:
        return "passed_one", "Passed the Senate", codes[PASSED_SENATE]
    reported = [codes[c] for c in REPORTED if c in codes]
    if reported:
        return "reported", "Out of committee", max(reported)
    return "introduced", "In committee", None


def build(congress: int) -> list[dict]:
    members, rollcalls, positions = load_congress(congress, pick=pick)
    calls_by_bill = {}
    for c in rollcalls:
        calls_by_bill.setdefault(c["bill"], []).append(c)
    failed_index = BUILD / "failed" / "index.json"
    failed = {(i["congress"], i["bill"]): i["id"] for i in
              (json.loads(failed_index.read_text()) if failed_index.exists() else [])}

    out_dir = BUILD / "bills" / str(congress)
    if out_dir.exists():
        shutil.rmtree(out_dir)  # bills that became law since the last run drop out
    index, seen = [], set()
    for bill in bill_records(congress):
        btype, number = (text(bill, "type") or "").upper(), text(bill, "number")
        if not btype or btype.lower() not in TYPES or (btype, number) in seen:
            continue
        seen.add((btype, number))
        actions = []
        for a in bill.findall("actions/item"):
            if a.findtext("sourceSystem/code") != "9":  # the Library of Congress's clean summary of each step
                continue
            entry = {"date": text(a, "actionDate"), "code": text(a, "actionCode"), "text": text(a, "text")}
            if any(e["date"] == entry["date"] and e["text"] == entry["text"] for e in actions):
                continue  # "Introduced in House" is listed under two codes
            actions.append(entry)
        actions.reverse()  # the record lists newest first; keep same-day steps in order
        actions.sort(key=lambda a: a["date"] or "")
        if bill.find("laws/item") is not None or any(a["code"] == BECAME_LAW for a in actions):
            continue  # it's a law now; the Laws pages have it
        if any(a["code"] in OVERRIDE_FAILED for a in actions):
            continue  # the veto stood, so the bill is dead; "Didn't pass" has it
        stage, stage_label, stage_date = stage_of(actions, text(bill, "originChamber"))

        first = {}
        for a in actions:
            first.setdefault(a["code"], a["date"])
        # Only a committee step before the first floor passage counts; a later one
        # is the second chamber's committee.
        passed = [first[c] for c in (PASSED_HOUSE, PASSED_SENATE) if c in first]
        reported = [first[c] for c in REPORTED if c in first and (not passed or first[c] <= min(passed))]
        steps = {"introduced": text(bill, "introducedDate"), "committee": min(reported) if reported else None,
                 "house": first.get(PASSED_HOUSE), "senate": first.get(PASSED_SENATE),
                 "president": first.get(PRESENTED)}

        key = f"{btype}{number}"
        votes = []
        for c in sorted(calls_by_bill.get(key, []), key=lambda c: (c["date"], c["session"], c["roll"])):
            pos = positions.get(c["key"], {})
            if not pos:
                continue
            votes.append({
                "chamber": c["chamber"], "roll": c["roll"], "date": c["date"], "kind": c["kind"],
                "question": c["question"], "result": c["result"], "required": c["required"],
                "yea": c["yea"], "nay": c["nay"],
                "by_party": tally(pos, members), "majority_party": chamber_control(pos, members, c["date"]),
                "members": [{"icpsr": i, "bioguide": members[i]["bioguide"], "name": members[i]["name"],
                             "party": members[i]["party"], "state": members[i]["state"], "vote": v}
                            for i, v in sorted(pos.items())],
            })
        # Color by who supplied the yes votes, like a law: the latest passage vote
        # in each chamber, or else the latest vote of any kind.
        passage = {v["chamber"]: v for v in votes if v["kind"] == "passage"}
        color_votes = list(passage.values()) or votes[-1:]

        cosponsors = [person(c) for c in bill.findall("cosponsors/item")
                      if not (c.findtext("sponsorshipWithdrawnDate"))]
        cos_party = {}
        for c in cosponsors:
            cos_party[c["party"] or "Other"] = cos_party.get(c["party"] or "Other", 0) + 1
        sponsor = person(bill.find("sponsors/item"))
        summaries = sorted(bill.findall("summaries/summary"),
                           key=lambda s: (s.findtext("actionDate") or "", s.findtext("updateDate") or ""))
        texts = sorted(bill.findall("textVersions/item"), key=lambda t: t.findtext("date") or "")
        text_url = None
        if texts:
            urls = [u.text for u in texts[-1].findall("formats/item/url") if u.text]
            text_url = next((u for u in urls if u.endswith(".htm")), None) or next(iter(urls), None)
        committees = []
        for c in bill.findall("committees/item"):
            name = text(c, "name")
            if name and name not in committees:
                committees.append(f"{text(c, 'chamber')} {name}" if text(c, "chamber") else name)
        latest = {"date": text(bill, "latestAction/actionDate"), "text": text(bill, "latestAction/text")}
        item_id = f"{congress}-{btype.lower()}{number}"
        failed_codes = [a for a in actions if a["code"] in (FAILED_HOUSE, FAILED_SENATE)]
        record = {
            "id": item_id,
            "congress": congress,
            "bill": f"{LABEL[btype]} {number}",
            "bill_type": btype,
            "title": text(bill, "title"),
            "short_title": short_title(bill),
            "introduced": text(bill, "introducedDate"),
            "origin": text(bill, "originChamber"),
            "policy_area": text(bill, "policyArea/name"),
            "sponsor": sponsor,
            "cosponsors": {"total": len(cosponsors), "by_party": cos_party},
            "committees": committees,
            "stage": stage,
            "stage_label": stage_label,
            "stage_date": stage_date,
            "steps": steps,
            "latest_action": latest,
            "actions": actions[-40:],
            "failed_vote": bool(failed_codes),
            "failed_id": failed.get((congress, f"{LABEL[btype]} {number}")),
            "official_summary": text(summaries[-1], "text") if summaries else None,
            "official_summary_version": text(summaries[-1], "actionDesc") if summaries else None,
            "text_url": text_url,
            "congress_gov_url": f"https://www.congress.gov/bill/{congress}th-congress/{BILL_TYPES[btype]}/{number}",
            "votes": votes,
            "party_color": party_color(color_votes) if color_votes else None,
            "control": {v["chamber"]: v["majority_party"] for v in color_votes},
            "summary": load_summary(f"bill-{item_id}"),
        }
        write_compact(out_dir / f"{item_id}.json", record)
        index.append({"id": item_id, "bill": record["bill"], "stage": stage, "latest": latest["date"],
                      "votes": len(votes), "summarized": bool(record["summary"])})
    index.sort(key=lambda i: i["latest"] or "", reverse=True)
    counts = {k: sum(1 for i in index if i["stage"] == k) for k, _ in STAGES}
    print(f"bills: Congress {congress}: {len(index)} pending bills {counts}")
    return index


def main() -> None:
    congress = int(sys.argv[1]) if len(sys.argv) > 1 else current_congress()
    index = build(congress)
    # Only the current Congress is shown: a bill that didn't pass by the end of
    # its Congress is dead and has to be introduced again.
    for old in (BUILD / "bills").glob("*"):
        if old.is_dir() and old.name != str(congress):
            shutil.rmtree(old)
    write_compact(BUILD / "bills" / "index.json", {"congress": congress, "bills": index})


if __name__ == "__main__":
    main()
