import type { Newsletter } from "@/lib/api/models";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const WHERE: Record<Newsletter["channel"], string> = { email: "by email", teams: "to Teams", log: "in the app only" };

/** "Every Monday at 07:00 (Brussels), by email to ana@example.com" */
export function schedule(n: Pick<Newsletter, "cadence" | "weekday" | "send_hour" | "channel" | "email">): string {
  const at = `${String(n.send_hour).padStart(2, "0")}:00 (Brussels)`;
  const when =
    n.cadence === "daily" ? `Every day at ${at}` : n.cadence === "weekly" ? `Every ${DAYS[n.weekday - 1]} at ${at}` : "When you press Send";
  const to = n.channel === "email" ? ` to ${n.email || "the address in your settings"}` : "";
  return `${when}, ${WHERE[n.channel]}${to}`;
}
