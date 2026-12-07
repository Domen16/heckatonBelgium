import type { SourceStatus } from "@/lib/api/models";
import { ToneBadge, type Tone } from "./tone-badge";

const STATUS: Record<SourceStatus, { label: string; tone: Tone }> = {
  approved: { label: "Approved", tone: "success" },
  proposed: { label: "Waiting for approval", tone: "warning" },
  rejected: { label: "Rejected", tone: "danger" },
  disabled: { label: "Disabled", tone: "neutral" },
};

export function StatusBadge({ status, className }: { status: SourceStatus; className?: string }) {
  const s = STATUS[status];
  return (
    <ToneBadge tone={s.tone} className={className}>
      {s.label}
    </ToneBadge>
  );
}
