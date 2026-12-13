// Compact list of every bill pending in the current Congress. Read by the
// "Bills in Congress Now" page (bills still in committee) and by the chat assistant.
// Each row: [id, bill, title, stage, stage_label, latest_action_date, topic,
//            sponsor, sponsor_party, sponsor_state, headline, bipartisan, recorded_votes, origin]
import { allBills, sponsorName, isBipartisan } from "../../lib/data.js";

export function GET() {
  const rows = allBills().map((b) => {
    const t = b.short_title || b.title || "";
    return [b.id, b.bill, t.length > 220 ? t.slice(0, 217) + "…" : t, b.stage, b.stage_label, b.latest_action?.date || "",
      b.policy_area || "", sponsorName(b.sponsor), b.sponsor?.party || "", b.sponsor?.state || "",
      b.summary?.headline || "", isBipartisan(b) ? 1 : 0, b.votes.length, b.origin === "Senate" ? "S" : "H"];
  });
  return new Response(JSON.stringify(rows), { headers: { "Content-Type": "application/json" } });
}
