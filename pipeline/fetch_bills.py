"""Download the status of every bill in the current Congress from GovInfo bulk data.

GovInfo publishes a BILLSTATUS XML record for every bill (sponsor, cosponsors,
committees, actions, recorded votes, official summaries), plus one zip per bill
type that it rebuilds about once a day. No API key is needed.

To stay cheap on every refresh, this keeps the zip in data/raw and only downloads
it again when GovInfo rebuilds it. Bills updated since the zip was built are
fetched one by one into an overrides folder, so the site is never more than a
couple of hours behind.

Only measures that can become law are covered: bills (H.R., S.) and joint
resolutions (H.J.Res., S.J.Res.). Simple and concurrent resolutions never go to
the President.

Writes data/raw/billstatus/<congress>/<type>.zip, <type>.meta.json and
data/raw/billstatus/<congress>/updates/<file>.xml.

Usage: python pipeline/fetch_bills.py [congress]
"""
import json
import sys
import time
from datetime import datetime

from common import RAW, cached, current_congress, fetch, write_json

BULK = "https://www.govinfo.gov/bulkdata"
TYPES = ("hr", "s", "hjres", "sjres")


def listing(path: str) -> list[dict]:
    data = fetch(f"{BULK}/json/{path}", headers={"Accept": "application/json"})
    return json.loads(data).get("files", [])


def modified(f: dict) -> str:
    """GovInfo's '12-Dec-2026 12:40' as a sortable '2026-12-12 12:40'."""
    return datetime.strptime(f["formattedLastModifiedTime"], "%d-%b-%Y %H:%M").strftime("%Y-%m-%d %H:%M")


def main() -> None:
    congress = int(sys.argv[1]) if len(sys.argv) > 1 else current_congress()
    out = RAW / "billstatus" / str(congress)
    updates = out / "updates"
    fetched = 0
    for btype in TYPES:
        try:
            files = listing(f"BILLSTATUS/{congress}/{btype}")
        except Exception as e:  # a new Congress has no folder until its first bills
            print(f"bills: no {btype} listing for Congress {congress} ({e})")
            continue
        zips = [f for f in files if f["name"].endswith(".zip")]
        meta_path = out / f"{btype}.meta.json"
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        zip_time = ""
        if zips:
            zip_time = modified(zips[0])
            zip_path = out / f"{btype}.zip"
            if meta.get("zip_modified") != zip_time or not zip_path.exists():
                try:
                    cached(zip_path, zips[0]["link"], refresh=True)
                except Exception as e:
                    if not zip_path.exists():
                        raise
                    # Keep the previous zip (and its updates) and try again next run,
                    # so a flaky download doesn't hold back votes and laws.
                    print(f"bills: could not download {zips[0]['name']} ({e!r}); keeping the previous copy")
                    continue
                meta = {"zip_modified": zip_time}
                # The new zip already holds every earlier one-by-one update.
                for old in updates.glob(f"BILLSTATUS-{congress}{btype}[0-9]*.xml"):
                    old.unlink()
                print(f"bills: downloaded {zips[0]['name']} ({zips[0]['formattedSize']}, built {zip_time})")
        # Records changed after the zip was built.
        newer = [f for f in files if f["name"].endswith(".xml") and modified(f) > zip_time]
        seen = meta.setdefault("updates", {})
        for f in newer:
            if seen.get(f["name"]) == modified(f):
                continue
            cached(updates / f["name"], f["link"], refresh=True)
            seen[f["name"]] = modified(f)
            fetched += 1
            time.sleep(0.1)
        write_json(meta_path, meta)
    print(f"bills: Congress {congress}: {fetched} records updated since the daily zip")


if __name__ == "__main__":
    main()
