#!/usr/bin/env bash
# Refresh the current Congress: new roll-call votes (including today's), new laws,
# executive orders, failed measures, bills still pending, and summaries for anything new.
# Run from the repo root. Needs CONGRESS_API_KEY; summaries also need
# CURRENT_LAW_ANTHROPIC_KEY or, in GitHub Actions, ANTHROPIC_FEDERATION_RULE_ID
# (skipped without either, so the votes still go out).
set -euo pipefail
# C is the Congress in session; F is the first one still changing, which is the
# previous Congress for the first weeks after a new one convenes (its last bills
# can still be signed), and otherwise C itself.
read -r F C < <(python3 -c 'import sys; sys.path.insert(0, "pipeline"); from common import refresh_congresses as r; c = r(); print(c[0], c[-1])')
python3 pipeline/fetch_votes.py "$F" "$C"
for c in $(seq "$F" "$C"); do python3 pipeline/fetch_recent_votes.py "$c"; done
python3 pipeline/fetch_laws.py "$F" "$C"
python3 pipeline/fetch_executive_orders.py
python3 pipeline/fetch_bills.py "$C"
# Phone numbers and contact forms; a failed download keeps yesterday's file.
python3 pipeline/fetch_contacts.py || echo "refresh: contact details not updated"
# Terms in office (who is serving, who has left, who is not sworn in yet); same fallback.
python3 pipeline/fetch_terms.py || echo "refresh: terms in office not updated"
python3 pipeline/build.py "$F" "$C"
python3 pipeline/build_failed.py "$F" "$C"
python3 pipeline/build_bills.py "$C"
rm -f .summaries-failed
if [ -n "${ANTHROPIC_FEDERATION_RULE_ID:-}${CURRENT_LAW_ANTHROPIC_KEY:-${ANTHROPIC_API_KEY:-}}" ]; then
  # A summary failure (bad key, API outage) must not hold back the votes and
  # laws built above: note it, let them be pushed, and the workflow fails after.
  if { [ "$F" = "$C" ] || python3 pipeline/summarize.py --congress "$F"; } &&
     python3 pipeline/summarize.py --congress "$C" --orders &&
     python3 pipeline/summarize.py --failed &&
     python3 pipeline/summarize.py --bills --congress "$C"; then
    # Put the new summaries into the built records.
    python3 pipeline/build.py "$F" "$C"
    python3 pipeline/build_failed.py "$F" "$C"
    python3 pipeline/build_bills.py "$C"
  else
    echo "refresh: summaries failed; publishing votes and laws without new summaries"
    touch .summaries-failed
  fi
else
  echo "refresh: no Anthropic key, skipping summaries"
fi
