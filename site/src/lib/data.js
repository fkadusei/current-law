// Loads the pipeline's output (data/build) at build time.
import fs from "node:fs";
import path from "node:path";

const BUILD = path.resolve(process.cwd(), "../data/build");
const read = (p) => JSON.parse(fs.readFileSync(path.join(BUILD, p), "utf8"));

let _laws;
export function allLaws() {
  if (_laws) return _laws;
  const dir = path.join(BUILD, "laws");
  _laws = [];
  for (const congress of fs.readdirSync(dir)) {
    const cdir = path.join(dir, congress);
    if (!fs.statSync(cdir).isDirectory()) continue;
    for (const f of fs.readdirSync(cdir)) {
      _laws.push(JSON.parse(fs.readFileSync(path.join(cdir, f), "utf8")));
    }
  }
  _laws.sort((a, b) => (b.enacted || "").localeCompare(a.enacted || ""));
  return _laws;
}

export const executiveOrders = () =>
  read("executive_orders.json").sort((a, b) => (b.signed || "").localeCompare(a.signed || ""));

export const membersIndex = () => read("members/index.json");

// Official DC phone, office and contact form for current members (fetch_contacts.py).
let _contacts;
export function memberContacts() {
  if (!_contacts) _contacts = fs.existsSync(path.join(BUILD, "members/contacts.json")) ? read("members/contacts.json") : {};
  return _contacts;
}

// Every member's terms in office (fetch_terms.py), keyed by bioguide id.
let _terms;
function memberTerms() {
  if (!_terms) _terms = fs.existsSync(path.join(BUILD, "members/terms.json")) ? read("members/terms.json") : {};
  return _terms;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
// "2025-03-13" -> "Mar 13, 2025"
export const shortDate = (d) => `${MONTHS[+d.slice(5, 7) - 1]} ${+d.slice(8, 10)}, ${d.slice(0, 4)}`;
// Terms end on January 3 (a few days later, in a few cases). Anything else means the
// member left partway through: resigned, died, or was appointed to another office.
const endedEarly = (end) => !/^\d{4}-01-0[1-9]$/.test(end);

/**
 * Where a member stands today, worked out from their terms when the site is built:
 *   status  "serving" | "incoming" | "former"
 *   role    the seat they hold now, will hold, or last held: {chamber, state, district, party, start, end}
 *   roles   every seat they have held, oldest first
 *   first / last  first day in Congress, and last (or scheduled last) day
 *   years   "2013–now", "2013–2025", or "From 2027"
 *   badge   short label: "In office", "Former", "Incoming"
 *   note    one line for the politician page
 * Falls back to the Voteview record (chamber, party, congresses) if the member is missing.
 */
export function memberStatus(m, today = new Date().toISOString().slice(0, 10)) {
  const t = memberTerms()[m.bioguide];
  if (!t?.roles?.length) {
    const cs = m.congresses ?? [];
    const a = 1787 + 2 * Math.min(...cs), b = 1789 + 2 * Math.max(...cs);
    const serving = b >= +today.slice(0, 4);
    return { status: serving ? "serving" : "former", badge: serving ? "In office" : "Former",
      role: { chamber: m.chamber, state: m.state, district: m.district, party: m.party }, roles: [],
      years: cs.length ? (serving ? `${a}–now` : `${a}–${b}`) : "", note: "" };
  }
  const roles = t.roles;
  const now = roles.find((r) => r.start <= today && today < r.end);
  const next = roles.find((r) => r.start > today);
  const lastRole = roles[roles.length - 1];
  const first = roles[0].start, last = lastRole.end;
  const seat = (r) => (r.chamber === "Senate" ? "senator" : "representative");
  if (now) {
    // The seat they hold now, and when they started in it without a break.
    let since = now.start;
    for (let i = roles.indexOf(now) - 1; i >= 0 && roles[i].chamber === now.chamber && roles[i].state === now.state; i--) since = roles[i].start;
    return { status: "serving", badge: "In office", role: now, roles, first, last,
      years: `${first.slice(0, 4)}–now`,
      note: `In office as ${seat(now)} since ${shortDate(since)}. Current term ends ${shortDate(now.end)}.` };
  }
  if (next) {
    const returning = roles.indexOf(next) > 0;
    return { status: "incoming", badge: "Incoming", role: next, roles, first, last,
      years: `From ${next.start.slice(0, 4)}`,
      note: `${returning ? "Returning to Congress" : "Elected"} as ${seat(next)}; takes office ${shortDate(next.start)}.` };
  }
  return { status: "former", badge: "Former", role: lastRole, roles, first, last,
    years: `${first.slice(0, 4)}–${last.slice(0, 4)}`,
    note: endedEarly(last)
      ? `No longer in Congress. Left office on ${shortDate(last)}, before the end of their term.`
      : `No longer in Congress. Last term ended ${shortDate(last)}.` };
}

// "Rep., AZ-9" / "Senator, AZ", with "Former" in front for anyone who has left.
export function seatLabel(st, { long = false } = {}) {
  const r = st.role;
  const dist = r.district && String(r.district) !== "0" ? r.district : null;
  const seat = r.chamber === "House"
    ? (long ? `Representative, ${r.state}${dist ? " district " + dist : ""}` : `Rep., ${r.state}${dist ? "-" + dist : ""}`)
    : `Senator, ${r.state}`;
  return st.status === "former" ? `Former ${seat}` : seat;
}

// "ROGERS, Harold Dallas (Hal)" -> "Hal Rogers"
export function displayName(raw) {
  if (!raw) return "Unknown";
  const i = raw.indexOf(",");
  const last = (i < 0 ? raw : raw.slice(0, i)).trim();
  let rest = i < 0 ? "" : raw.slice(i + 1);
  const SUFFIX = /(?:^|[\s,])(Jr\.?|Sr\.?|II|III|IV)(?=$|[\s,])/;
  const sm = rest.match(SUFFIX);
  const suffix = sm ? sm[1].replace(/^(Jr|Sr)$/, "$1.") : "";
  if (sm) rest = rest.replace(SUFFIX, " ");
  rest = rest.replace(/,/g, " ").trim();
  const nick = rest.match(/\(([^)]+)\)/);
  const first = nick ? nick[1] : rest.split(/\s+/)[0];
  const title = (s) => s.toLowerCase().replace(/(^|[\s'-])(\p{L})/gu, (m, a, b) => a + b.toUpperCase())
    .replace(/\bMc(\p{L})/gu, (m, a) => "Mc" + a.toUpperCase());
  return `${title(first)} ${title(last)}${suffix ? " " + suffix : ""}`.trim();
}

export const PARTY_NAME = { R: "Republican", D: "Democratic", I: "Independent", Other: "Other" };
export const CHAMBER_NAME = { House: "House", Senate: "Senate" };

export function congressLabel(n) {
  const start = 1789 + 2 * (n - 1);
  const s = n % 100 >= 11 && n % 100 <= 13 ? "th" : { 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th";
  return `${n}${s} Congress (${start}–${start + 1})`;
}

export function formatDate(iso) {
  if (!iso) return "";
  const d = new Date(iso + "T12:00:00Z");
  return d.toLocaleDateString("en-US", { year: "numeric", month: "long", day: "numeric", timeZone: "UTC" });
}

// Color for a law: red or blue by the party that supplied most yes votes,
// darker the more one-sided. Gray when there was no recorded vote.
export function lawColor(pc) {
  if (!pc || pc.side === "tie") return { cls: "none", bg: "var(--neutral-bg)", fg: "var(--text)" };
  const hue = pc.side === "R" ? 356 : 216;
  const light = Math.round(82 - pc.shade * 46); // 82% (even split) -> 36% (one party only)
  return {
    cls: pc.side,
    bg: `hsl(${hue} 72% ${light}%)`,
    fg: light < 58 ? "#fff" : "#111",
  };
}

export function passedByLabel(law) {
  const pc = law.party_color;
  if (!law.recorded_vote) return "Passed without a recorded vote";
  if (!pc || pc.side === "tie") return "Passed with equal support from both parties";
  return `Passed by a ${PARTY_NAME[pc.side]} majority (${Math.round(pc.share * 100)}% of yes votes)`;
}

export function controlLabel(law) {
  const c = law.control || {};
  return ["House", "Senate"].filter((ch) => c[ch]).map((ch) => `${PARTY_NAME[c[ch]]} ${ch}`).join(" · ");
}

export function partyLineLabel(law) {
  const pl = law.party_color?.party_line;
  if (pl === "D") return "No Republican voted yes";
  if (pl === "R") return "No Democrat voted yes";
  return null;
}

export function slugPresident(p) { return p?.id; }

export function lawTitle(law) {
  return law.summary?.headline && law.title?.length > 140 ? law.title.slice(0, 137) + "…" : law.title;
}

// Every recorded vote a member cast on a law, keyed by bioguide id.
let _records;
export function memberRecords() {
  if (_records) return _records;
  _records = new Map();
  for (const law of allLaws()) {
    for (const v of law.votes) {
      for (const m of v.members) {
        if (!m.bioguide) continue;
        if (!_records.has(m.bioguide)) _records.set(m.bioguide, []);
        _records.get(m.bioguide).push({ law, chamber: v.chamber, vote: m.vote });
      }
    }
  }
  return _records;
}

export const PRESIDENT_INFO = {
  nixon: { years: "1969–1974" }, ford: { years: "1974–1977" }, carter: { years: "1977–1981" },
  reagan: { years: "1981–1989" }, "bush-hw": { years: "1989–1993" }, clinton: { years: "1993–2001" },
  "bush-w": { years: "2001–2009" }, obama: { years: "2009–2017" }, "trump-1": { years: "2017–2021", note: "First term" },
  biden: { years: "2021–2025" }, "trump-2": { years: "2025–present", note: "Second term" },
};

// Stripe Payment Link for reader tips. Leave empty to hide every "Support" button.
export const SUPPORT_URL = "";

// Which chambers the yes-vote counts come from, e.g. "House + Senate" or "House only".
export function yesScope(control) {
  const ch = Object.keys(control || {});
  return ch.length > 1 ? "House + Senate" : ch.length ? `${ch[0]} only` : "";
}

// ---- Bills, resolutions and motions that failed a floor vote (data/build/failed) ----
let _failed;
export function allFailed() {
  if (_failed) return _failed;
  const dir = path.join(BUILD, "failed");
  _failed = [];
  if (!fs.existsSync(dir)) return _failed;
  for (const congress of fs.readdirSync(dir)) {
    const cdir = path.join(dir, congress);
    if (!fs.statSync(cdir).isDirectory()) continue;
    for (const f of fs.readdirSync(cdir)) _failed.push(JSON.parse(fs.readFileSync(path.join(cdir, f), "utf8")));
  }
  _failed.sort((a, b) => (b.failed_on || "").localeCompare(a.failed_on || "") || b.votes.at(-1).roll - a.votes.at(-1).roll);
  return _failed;
}

const NEEDED = { "2/3": "two-thirds", "3/5": "60 votes" };
export const FAILED_KIND = {
  defeated: "Voted down",
  blocked: "Blocked in the Senate",
  set_aside: "Shelved by the House",
  veto_sustained: "Veto stood",
  acquitted: "Acquitted",
};

// One line saying how it failed, e.g. "Blocked in the Senate: 57–43, needed 60 votes".
export function failedLabel(item) {
  const v = item.votes.at(-1);
  const score = `${v.yea}–${v.nay}`;
  const need = NEEDED[v.required];
  switch (item.kind) {
    case "set_aside": {
      const how = /refer/i.test(v.question) ? "sent it to committee" : "tabled it";
      return `The House ${how}, ${score}`;
    }
    case "blocked":
      if (/discharge/i.test(v.question)) return `Senate refused to pull it out of committee, ${score}`;
      if (/cloture/i.test(v.question)) return `Blocked in the Senate: ${score}, needed ${need || "a majority"}`;
      return `Senate refused to take it up, ${score}`;
    case "veto_sustained":
      return `Veto override failed in the ${v.chamber}, ${score} (needed two-thirds)`;
    case "acquitted":
      return `Senate acquitted: ${score} to convict (needed two-thirds)`;
    default:
      return v.yea > v.nay && need
        ? `Fell short of the ${need} needed in the ${v.chamber}, ${score}`
        : `Voted down in the ${v.chamber}, ${score}`;
  }
}

// "Backed mostly by Democrats (98% of votes for it)"
export function supportLabel(item) {
  const sc = item.support_color;
  if (!sc) return "No recorded support";
  if (sc.side === "tie") return "Equal support from both parties";
  return `Backed mostly by ${sc.side === "D" ? "Democrats" : "Republicans"} (${sc.share < 1 ? Math.min(99, Math.round(sc.share * 100)) : 100}% of votes for it)`;
}

export function failedPartyLine(item) {
  const pl = item.support_color?.party_line;
  if (pl === "D") return "No Republican voted for it";
  if (pl === "R") return "No Democrat voted for it";
  return null;
}

// What a "yes" meant on a vote, when it isn't obvious.
export function yesMeant(vote) {
  if (vote.kind === "set_aside") return /refer/i.test(vote.question)
    ? "On this vote, Yes meant sending the resolution to committee (shelving it). No meant keeping it alive."
    : "On this vote, Yes meant tabling the resolution (killing it). No meant keeping it alive.";
  if (/cloture/i.test(vote.question)) return "On this vote, Yes meant ending debate so the Senate could move ahead. Ending debate takes 60 votes.";
  if (/proceed/i.test(vote.question)) return "On this vote, Yes meant taking the measure up for debate.";
  if (/discharge/i.test(vote.question)) return "On this vote, Yes meant pulling the measure out of committee for a vote.";
  if (/guilty/i.test(vote.question)) return "On this vote, Yes meant guilty. Conviction takes two-thirds of the Senate.";
  if (/overrid|objections/i.test(vote.question)) return "On this vote, Yes meant overriding the veto. That takes two-thirds.";
  if (vote.required === "2/3") return "This vote needed two-thirds to pass.";
  return null;
}

// ---- Bills still pending in the current Congress (data/build/bills) ----
let _bills;
export function allBills() {
  if (_bills) return _bills;
  _bills = [];
  const dir = path.join(BUILD, "bills");
  if (!fs.existsSync(dir)) return _bills;
  for (const congress of fs.readdirSync(dir)) {
    const cdir = path.join(dir, congress);
    if (!fs.statSync(cdir).isDirectory()) continue;
    for (const f of fs.readdirSync(cdir)) _bills.push(JSON.parse(fs.readFileSync(path.join(cdir, f), "utf8")));
  }
  _bills.sort((a, b) => (b.latest_action?.date || "").localeCompare(a.latest_action?.date || "") || a.id.localeCompare(b.id));
  return _bills;
}

// Furthest step reached, in order.
export const BILL_STAGES = {
  introduced: "In committee",
  reported: "Out of committee",
  passed_one: "Passed one chamber",
  passed_both: "Passed both chambers",
  to_president: "Sent to the President",
  vetoed: "Vetoed",
};
export const STAGE_RANK = Object.fromEntries(Object.keys(BILL_STAGES).map((k, i) => [k, i]));

// The steps every bill has to clear, in the order its chambers take it up.
export function billSteps(bill) {
  const s = bill.steps || {};
  const chambers = bill.origin === "Senate" ? ["senate", "house"] : ["house", "senate"];
  const label = { house: "Passed House", senate: "Passed Senate" };
  const list = [
    { key: "introduced", label: "Introduced", date: s.introduced },
    { key: "committee", label: "Out of committee", date: s.committee },
    ...chambers.map((c) => ({ key: c, label: label[c], date: s[c] })),
    { key: "president", label: "To the President", date: s.president },
  ];
  // A bill can skip committee (or the committee step can go unrecorded) and still
  // pass: count a step as cleared when any later one is.
  let reached = -1;
  list.forEach((st, i) => { if (st.date) reached = i; });
  return list.map((st, i) => ({ ...st, done: i <= reached, skipped: i < reached && !st.date }));
}

// "Rep. Ezell, Mike [R-MS-4]" -> "Rep. Mike Ezell"
export function sponsorName(sp) {
  if (!sp) return "Unknown";
  const title = (sp.name || "").match(/^(Rep|Sen|Del|Rescom)\.?/)?.[0];
  const t = { Rep: "Rep.", "Rep.": "Rep.", Sen: "Sen.", "Sen.": "Sen.", Del: "Del.", "Del.": "Del.", Rescom: "Res. Comm.", "Rescom.": "Res. Comm." }[title] || "";
  return `${t} ${sp.first || ""} ${sp.last || ""}`.replace(/\s+/g, " ").trim();
}

export function sponsorTag(sp) {
  if (!sp) return "";
  return `${sp.party || "?"}-${sp.state || "?"}${sp.district && sp.district !== "0" ? "-" + sp.district : ""}`;
}

// "12 Democrats, 8 Republicans" (party data, so the page may color it)
export function cosponsorLabel(c) {
  if (!c?.total) return "No cosponsors";
  const d = c.by_party?.D || 0, r = c.by_party?.R || 0, other = c.total - d - r;
  const parts = [];
  if (d) parts.push(`${d} Democrat${d === 1 ? "" : "s"}`);
  if (r) parts.push(`${r} Republican${r === 1 ? "" : "s"}`);
  if (other) parts.push(`${other} independent${other === 1 ? "" : "s"}`);
  return parts.join(", ");
}

export const isBipartisan = (bill) => {
  const c = bill.cosponsors?.by_party || {};
  const sp = bill.sponsor?.party;
  const parties = new Set([sp, ...Object.keys(c).filter((p) => c[p] > 0)].filter((p) => p === "D" || p === "R"));
  return parties.size === 2;
};

export function billYesLabel(bill) {
  const pc = bill.party_color;
  if (!bill.votes?.length) return null;
  if (!pc || pc.side === "tie") return "Equal yes votes from both parties";
  return `Yes votes mostly ${pc.side === "D" ? "Democratic" : "Republican"} (${Math.round(pc.share * 100)}%)`;
}
