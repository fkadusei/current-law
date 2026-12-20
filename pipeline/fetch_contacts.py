"""Official contact details for every current member of Congress.

Source: the public-domain congress-legislators dataset (unitedstates project),
which is kept up to date from House and Senate records. Writes
data/build/members/contacts.json, keyed by Bioguide ID:

  {"C000127": {"phone": "202-224-3441", "office": "511 Hart Senate Office Building",
               "address": "...", "website": "https://...", "contact_form": "https://..."}}

Members of Congress do not publish email addresses; constituents write to them
through the contact form on their official website, so that is what we link.

Usage: python pipeline/fetch_contacts.py
"""
from common import BUILD, fetch_json, write_json

URL = "https://unitedstates.github.io/congress-legislators/legislators-current.json"
OUT = BUILD / "members" / "contacts.json"


def https(url: str | None) -> str | None:
    if not url:
        return None
    return "https://" + url.split("://", 1)[1] if url.startswith("http://") else url


def main() -> None:
    people = fetch_json(URL)
    contacts = {}
    for p in people:
        bioguide = p.get("id", {}).get("bioguide")
        term = (p.get("terms") or [{}])[-1]
        if not bioguide:
            continue
        rec = {
            "phone": term.get("phone"),
            "office": term.get("office"),
            "address": term.get("address"),
            "website": https(term.get("url")),
            "contact_form": https(term.get("contact_form")),
        }
        contacts[bioguide] = {k: v for k, v in rec.items() if v}
    # A bad download (empty or truncated) must not wipe out the contacts we have.
    if len(contacts) < 500:
        raise SystemExit(f"fetch_contacts: only {len(contacts)} members in the download, keeping the old file")
    write_json(OUT, dict(sorted(contacts.items())))
    print(f"fetch_contacts: {len(contacts)} members, "
          f"{sum('phone' in c for c in contacts.values())} with a phone number")


if __name__ == "__main__":
    main()
