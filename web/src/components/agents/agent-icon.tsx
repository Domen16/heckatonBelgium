import {
  Banknote, Newspaper, BookOpenText, Briefcase, Building2, Download, FileSearch, FlaskConical, GitMerge, MessageSquareText,
  Cpu, FileText, Globe2, Network, Quote, Radar, Send, ShieldCheck, Target, type LucideIcon,
} from "lucide-react";
import type { AgentKey } from "@/lib/api/models";
import { AGENT_INFO } from "@/lib/domain/agents";
import { cn } from "@/lib/utils";

export const AGENT_ICON: Record<AgentKey, LucideIcon> = {
  onboarding: FileSearch,
  collector: Download,
  detector: Radar,
  graph: Network,
  positions: Quote,
  companies: Building2,
  resolver: GitMerge,
  technology: Cpu,
  geopolitics: Globe2,
  financial: Banknote,
  news: Newspaper,
  strategy: Target,
  report: FileText,
  ask: MessageSquareText,
  digest: BookOpenText,
  briefer: Briefcase,
  verifier: ShieldCheck,
  evals: FlaskConical,
  delivery: Send,
};

/** The agent's icon in a soft square, the same everywhere on the operations pages. */
export function AgentIcon({ agent, className }: { agent: AgentKey; className?: string }) {
  const Icon = AGENT_ICON[agent];
  return (
    <span
      className={cn("inline-flex size-7 shrink-0 items-center justify-center rounded-md bg-brand-soft text-brand-strong", className)}
      title={AGENT_INFO[agent].name}
    >
      <Icon className="size-4" aria-hidden />
    </span>
  );
}
