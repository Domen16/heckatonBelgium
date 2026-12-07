/**
 * Source registry rules as the UI needs them. The database triggers are the authority; this only
 * decides which buttons to offer and when to warn, so the UI never offers a move the database refuses.
 */
import type { SourceDetail, SourceStatus } from "@/lib/api/models";

export type SourceAction = "approve" | "reject" | "disable" | "reopen";

/** Allowed status moves (same table as 05_source_registry.sql). */
export const SOURCE_MOVES: Record<SourceStatus, SourceAction[]> = {
  proposed: ["approve", "reject"],
  approved: ["disable", "reopen"],
  disabled: ["approve", "reopen"],
  rejected: ["reopen"],
};

/** The permission each move needs (role_permissions). */
export const ACTION_PERMISSION: Record<SourceAction, string> = {
  approve: "approve",
  reject: "approve",
  disable: "approve",
  reopen: "propose",
};

export function allowedActions(status: SourceStatus, permissions: string[]): SourceAction[] {
  return SOURCE_MOVES[status].filter((a) => permissions.includes(ACTION_PERMISSION[a]));
}

/** Four-eyes: whoever last put the source into "proposed" may not approve it. */
export function fourEyesBlocks(source: Pick<SourceDetail, "status" | "history">, username: string): boolean {
  if (source.status !== "proposed") return false;
  const last = [...source.history].reverse().find((h) => h.new_status === "proposed");
  return last?.actor === username;
}
