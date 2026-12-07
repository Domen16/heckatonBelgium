import type { Severity } from "@/lib/api/models";
import { TONE_BAR, ToneBadge, type Tone } from "./tone-badge";

const SEVERITY: Record<Severity, { label: string; tone: Tone }> = {
  major: { label: "Major", tone: "danger" },
  notable: { label: "Notable", tone: "warning" },
  info: { label: "Info", tone: "info" },
};

export function severityLabel(s: Severity) {
  return (SEVERITY[s] ?? SEVERITY.info).label;
}

/** The colour class for a severity's side bar or dot. */
export function severityBar(s: Severity) {
  return TONE_BAR[(SEVERITY[s] ?? SEVERITY.info).tone];
}

export function SeverityBadge({ severity, className }: { severity: Severity; className?: string }) {
  const s = SEVERITY[severity] ?? SEVERITY.info;
  return (
    <ToneBadge tone={s.tone} uppercase className={className}>
      {s.label}
    </ToneBadge>
  );
}
