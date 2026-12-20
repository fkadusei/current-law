// Every member of Congress on the site: [page id, name, party, state, chamber, district, congresses, status, status note].
// Party and seat are the ones held now (or last held); status is "serving", "former" or "incoming".
import { membersIndex, memberStatus, displayName } from "../../lib/data.js";
export function GET() {
  const rows = membersIndex().filter((m) => m.bioguide).map((m) => {
    const st = memberStatus(m), r = st.role;
    return [m.bioguide, displayName(m.name), r.party, r.state, r.chamber, r.district ?? "", m.congresses ?? [], st.status, st.note];
  });
  return new Response(JSON.stringify(rows), { headers: { "Content-Type": "application/json" } });
}
