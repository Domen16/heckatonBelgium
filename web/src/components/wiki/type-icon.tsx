import { BellRing, Cpu, Database, FileText, LineChart, Tags, type LucideIcon } from "lucide-react";
import type { SearchType } from "@/lib/api/models";
import { groupStyle } from "@/components/graph/kinds";

const ICON: Record<Exclude<SearchType, "entity">, LucideIcon> = {
  document: FileText,
  topic: Tags,
  series: LineChart,
  source: Database,
  alert: BellRing,
  tech: Cpu,
};

/** The icon for a search type; entities use their kind's icon and colour, as in the graph. */
export function TypeIcon({ type, kind, className }: { type: SearchType; kind?: string | null; className?: string }) {
  if (type === "entity") {
    const g = groupStyle(kind ?? "organisation");
    const Icon = g.icon;
    return <Icon className={className} style={{ color: `var(--kind-${g.key})` }} aria-hidden />;
  }
  const Icon = ICON[type];
  return <Icon className={className ?? ""} aria-hidden />;
}
