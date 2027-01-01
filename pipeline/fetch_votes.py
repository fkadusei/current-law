"""Download roll-call votes and member lists from Voteview for each Congress.

Voteview (UCLA) publishes every House and Senate roll-call vote with each
member's position, so this covers 1973 to today without an API key.

Usage: python pipeline/fetch_votes.py [first_congress] [last_congress]
"""
import sys
import urllib.error

from common import FIRST_CONGRESS, RAW, cached, current_congress, refresh_congresses

BASE = "https://voteview.com/static/data/out"


def main() -> None:
    first = int(sys.argv[1]) if len(sys.argv) > 1 else FIRST_CONGRESS
    last = int(sys.argv[2]) if len(sys.argv) > 2 else current_congress()
    for congress in range(first, last + 1):
        refresh = congress in refresh_congresses()  # a live Congress keeps changing
        missing = []
        for chamber in ("H", "S"):
            for kind in ("rollcalls", "votes", "members"):
                name = f"{chamber}{congress:03d}_{kind}.csv"
                path = RAW / "voteview" / name
                try:
                    cached(path, f"{BASE}/{kind}/{name}", refresh=refresh)
                except urllib.error.HTTPError as e:
                    # Voteview adds a new Congress's files some time after it
                    # convenes; until then there is nothing to download.
                    if e.code != 404 or congress != current_congress():
                        raise
                    missing.append(name)
        if missing:
            print(f"votes: Congress {congress}: Voteview has no files yet ({', '.join(missing)})")
        else:
            print(f"votes: Congress {congress} done")


if __name__ == "__main__":
    main()
