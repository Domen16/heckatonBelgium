import {
  Bell, BookOpenText, Bot, Building2, CalendarDays, ChartColumnBig, Cpu, Database, Eye, FileText, Globe2, Inbox, LayoutGrid, LayoutDashboard, Library, Mail,
  Network, Newspaper, ChartSpline, Scale, Settings, Sparkles, Target, UserRoundCog, UtilityPole, type LucideIcon,
} from "lucide-react";

/** Screens grouped by what the user is doing: today's attention, one subject, research, running the system. */
export type NavGroup = "Today" | "Areas" | "Research" | "Admin";
/** which count from GET /shell a badge shows */
export type NavBadge = "unread" | "review";

export interface NavItem {
  href: string;
  label: string;
  short: string; // for the phone tab bar
  icon: LucideIcon;
  group: NavGroup;
  /** shown only to users whose /me permissions include this */
  permission: string;
  badge?: NavBadge;
  /** in the phone tab bar (the rest is under "More") */
  phone?: boolean;
  /** phone tab bar only, not in the sidebar (e.g. the Areas hub: the sidebar lists the areas themselves) */
  phoneOnly?: boolean;
  /** not built yet: listed (desktop only) but not clickable */
  soon?: boolean;
}

export const NAV_GROUPS: NavGroup[] = ["Today", "Areas", "Research", "Admin"];

/** Every screen, grouped as in the sidebar. Visibility follows the permissions /me returns. */
export const NAV: NavItem[] = [
  // the personalised homepage: widgets of the user's persona (common/personas.json), ranked for them
  { href: "/workspace", label: "My workspace", short: "Home", icon: UserRoundCog, group: "Today", permission: "read", phone: true },
  { href: "/overview", label: "Overview", short: "Today", icon: LayoutGrid, group: "Today", permission: "read" },
  { href: "/feed", label: "Feed", short: "Feed", icon: Bell, group: "Today", permission: "read", badge: "unread" },
  { href: "/official", label: "Official sources", short: "Official", icon: Newspaper, group: "Today", permission: "read" },
  // client and stakeholder meetings: plan, a checked brief, notes and follow-ups (migration 56)
  { href: "/meetings", label: "Meetings", short: "Meetings", icon: CalendarDays, group: "Today", permission: "read" },
  { href: "/strategy", label: "Strategic impact", short: "Strategy", icon: Target, group: "Today", permission: "read" },
  { href: "/areas", label: "All areas", short: "Areas", icon: LayoutDashboard, group: "Areas", permission: "read", phone: true, phoneOnly: true },
  { href: "/areas/markets", label: "Markets", short: "Markets", icon: ChartColumnBig, group: "Areas", permission: "read" },
  { href: "/areas/regulation", label: "Regulation", short: "Regulation", icon: Scale, group: "Areas", permission: "read" },
  { href: "/areas/companies", label: "Companies", short: "Companies", icon: Building2, group: "Areas", permission: "read" },
  { href: "/areas/grid", label: "Grid & outages", short: "Grid", icon: UtilityPole, group: "Areas", permission: "read" },
  { href: "/areas/technology", label: "Technology", short: "Tech", icon: Cpu, group: "Areas", permission: "read" },
  { href: "/areas/geopolitics", label: "Geopolitics", short: "Geo", icon: Globe2, group: "Areas", permission: "read" },
  { href: "/ask", label: "Ask", short: "Ask", icon: Sparkles, group: "Research", permission: "ask", phone: true },
  // live balancing charts (GET /live) and charts the Ask agent draws on request
  { href: "/visualizer", label: "Visualizer", short: "Charts", icon: ChartSpline, group: "Research", permission: "read" },
  { href: "/reports", label: "Reports", short: "Reports", icon: FileText, group: "Research", permission: "read" },
  { href: "/newsletters", label: "Newsletters", short: "Letters", icon: Mail, group: "Research", permission: "read" },
  { href: "/digests", label: "Digests", short: "Digests", icon: BookOpenText, group: "Research", permission: "read" },
  { href: "/wiki", label: "Wiki & search", short: "Search", icon: Library, group: "Research", permission: "read", phone: true },
  { href: "/graph", label: "Knowledge Graph", short: "Graph", icon: Network, group: "Research", permission: "read" },
  { href: "/watches", label: "Watches", short: "Watches", icon: Eye, group: "Admin", permission: "read" },
  { href: "/sources", label: "Sources", short: "Sources", icon: Database, group: "Admin", permission: "read" },
  // admins: the agents' activity trail holds every user's questions
  { href: "/agents", label: "AI Agents", short: "Agents", icon: Bot, group: "Admin", permission: "manage_users" },
  { href: "/review", label: "Review Queue", short: "Review", icon: Inbox, group: "Admin", permission: "read", badge: "review" },
  { href: "/settings", label: "Settings", short: "Settings", icon: Settings, group: "Admin", permission: "read" },
];

export function navFor(permissions: string[]): NavItem[] {
  return NAV.filter((n) => permissions.includes(n.permission));
}

