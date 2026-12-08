import { Building2, ChartColumnBig, Cpu, Globe2, Scale, UtilityPole, type LucideIcon } from "lucide-react";
import type { IntelCategory } from "@/lib/api/models";

/** The subject areas. Each has one working screen with the same sections. */
export interface Area {
  key: "markets" | "regulation" | "companies" | "grid" | "technology" | "geopolitics";
  label: string;
  href: string;
  icon: LucideIcon;
  /** the colour of the matching graph kind, so an area looks like its entities */
  color: string;
  blurb: string;
  /** the intel-card categories that feed "What changed" */
  categories: IntelCategory[];
  /** a starter question for Ask (filled in, never sent automatically) */
  ask: string;
}

export const AREAS: Area[] = [
  {
    key: "markets",
    label: "Markets",
    href: "/areas/markets",
    icon: ChartColumnBig,
    color: "var(--kind-product)",
    blurb: "Imbalance and balancing prices, FCR, day-ahead and flows, with unusual days flagged",
    categories: ["market"],
    ask: "What was unusual in the Belgian balancing market this week, and why?",
  },
  {
    key: "regulation",
    label: "Regulation",
    href: "/areas/regulation",
    icon: Scale,
    color: "var(--kind-regulation)",
    blurb: "Consultations closing, decisions and dates of effect from CREG, ACER and the EU",
    categories: ["regulatory"],
    ask: "Which open consultations should Elia answer before they close, and what do they change?",
  },
  {
    key: "companies",
    label: "Companies",
    href: "/areas/companies",
    icon: Building2,
    color: "var(--kind-organisation)",
    blurb: "Tracked companies and public bodies, what they said and where their stance changed",
    categories: ["companies"],
    ask: "Which companies changed their position on a topic that matters to Elia?",
  },
  {
    key: "grid",
    label: "Grid & outages",
    href: "/areas/grid",
    icon: UtilityPole,
    color: "var(--kind-tso)",
    blurb: "Generation and grid outages in Belgium, planned and forced, plus tenders",
    categories: ["outages", "infrastructure"],
    ask: "Which outages reduce available capacity in Belgium in the next two weeks?",
  },
  {
    key: "technology",
    label: "Technology",
    href: "/areas/technology",
    icon: Cpu,
    color: "var(--kind-event)",
    blurb: "Storage, electrification, hydrogen and more: capacity, cost and milestones",
    categories: ["technology"],
    ask: "What are the most important new storage and flexibility projects near Belgium?",
  },
  {
    key: "geopolitics",
    label: "Geopolitics",
    href: "/areas/geopolitics",
    icon: Globe2,
    color: "var(--kind-regulation)",
    blurb: "Gas supply, sanctions, critical materials, infrastructure security and conflicts that reach the grid",
    categories: ["geopolitics"],
    ask: "Which geopolitical developments could affect Belgium's security of supply this winter?",
  },
];

export const areaByKey = (k: Area["key"]) => AREAS.find((a) => a.key === k)!;
export const askHref = (q: string) => `/ask?q=${encodeURIComponent(q)}`;
