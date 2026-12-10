import type { AskResult } from "./models";

/** GET /meetings (migration 56): one of my meetings with a tracked company. */
export interface MeetingRow {
  id: number;
  company_id: number;
  company: string;
  meeting_on: string;
  topic: string | null;
  event_day: string | null;
  created_at: string;
  upcoming: boolean;
  briefs: number;
  last_brief_at: string | null;
  open_follow_ups: number;
}

export interface MeetingNote {
  id: number;
  kind: "note" | "follow_up";
  text: string;
  done: boolean;
  done_at: string | null;
  created_by: string;
  created_at: string;
}

export interface MeetingBriefSummary { id: number; created_at: string; kind: "positions" | "outlook"; topic: string | null; cost_usd: number }
export interface MeetingBriefFull { id: number; created_at: string; kind: "positions" | "outlook"; markdown: string; result: AskResult | null }

/** GET /meetings/{id} */
export interface MeetingDetail extends Omit<MeetingRow, "upcoming" | "briefs" | "last_brief_at" | "open_follow_ups"> {
  owner: string;
  briefs: MeetingBriefSummary[];
  latest_brief: MeetingBriefFull | null;
  notes: MeetingNote[];
}

/** GET /workspace/capacity */
export interface CapacityDay {
  day: string;
  blocks: number;
  source_id: number | null;
  afrr_cost?: number;
  mfrr_cost?: number;
  afrr_price?: number;
  mfrr_price?: number;
  separate_est?: number;
  joint_est?: number;
}
export interface CapacityData {
  days: CapacityDay[];
  totals: { afrr_cost: number; mfrr_cost: number; separate_est: number; joint_est: number; saving_est: number; saving_pct: number | null };
  note: string;
  source: string;
}
