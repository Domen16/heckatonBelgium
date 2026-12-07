import type { LucideIcon } from "lucide-react";
import { ExternalLink as LinkIcon } from "lucide-react";
import { BackLink } from "@/components/back-link";
import { DefinitionList } from "@/components/definition-list";
import { safeHttpUrl } from "@/lib/url";

/** Title block of every wiki page: icon tile, title, one line of what it is. */
export function ArticleHeader({
  icon: Icon,
  color = "var(--primary)",
  title,
  subtitle,
  back = { href: "/wiki", label: "Wiki" },
}: {
  icon: LucideIcon;
  color?: string;
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  back?: { href: string; label: string };
}) {
  return (
    <>
      <BackLink href={back.href}>{back.label}</BackLink>
      <header className="mb-4 flex items-start gap-3 border-b pb-4">
        <span className="grid size-12 shrink-0 place-items-center rounded-lg" style={{ background: `color-mix(in oklab, ${color} 16%, var(--card))` }}>
          <Icon className="size-6" style={{ color }} aria-hidden />
        </span>
        <div className="min-w-0">
          <h1 className="font-heading text-2xl font-semibold tracking-tight break-words">{title}</h1>
          {subtitle && <p className="mt-0.5 text-sm text-muted-foreground">{subtitle}</p>}
        </div>
      </header>
    </>
  );
}

/** Main column + infobox on the right (on top on phones). */
export function ArticleLayout({ infobox, children }: { infobox: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
      <aside className="order-first space-y-4 lg:order-last" aria-label="Infobox">
        {infobox}
      </aside>
      <div className="min-w-0 space-y-7">{children}</div>
    </div>
  );
}

export function Infobox({
  title,
  items,
  children,
}: {
  title: React.ReactNode;
  items: [string, React.ReactNode | null | undefined][];
  children?: React.ReactNode;
}) {
  return (
    <div className="rounded-lg border bg-card p-4 shadow-xs">
      <h2 className="mb-3 text-sm font-semibold break-words">{title}</h2>
      <DefinitionList items={items} />
      {children && <div className="mt-3 flex flex-wrap gap-2 border-t pt-3">{children}</div>}
    </div>
  );
}

export function Section({
  id,
  title,
  icon: Icon,
  hint,
  count,
  children,
}: {
  id: string;
  title: string;
  icon: React.ComponentType<{ className?: string }>;
  hint?: string;
  count?: number;
  children: React.ReactNode;
}) {
  return (
    <section id={id} aria-labelledby={`${id}-h`} className="scroll-mt-20">
      <h2 id={`${id}-h`} className="mb-2 flex items-center gap-2 border-b pb-1.5 text-lg font-semibold">
        <Icon className="size-4 text-primary" aria-hidden /> {title}
        {count != null && <span className="text-sm font-normal text-muted-foreground">{count}</span>}
      </h2>
      {hint && <p className="-mt-1 mb-2 text-xs text-muted-foreground">{hint}</p>}
      {children}
    </section>
  );
}

export function QuoteBlock({ children }: { children: React.ReactNode }) {
  return <blockquote className="mt-1 border-l-2 border-primary/40 pl-2 text-xs text-foreground/80 italic">&ldquo;{children}&rdquo;</blockquote>;
}

/** Original page link (http/https only). */
export function OriginalLink({ url, children = "Original" }: { url: string | null | undefined; children?: React.ReactNode }) {
  const href = safeHttpUrl(url);
  if (!href) return null;
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-sm text-primary hover:underline">
      {children} <LinkIcon className="size-3" aria-hidden />
    </a>
  );
}

export function Muted({ children }: { children: React.ReactNode }) {
  return <p className="rounded-lg border border-dashed bg-surface px-4 py-5 text-center text-sm text-muted-foreground">{children}</p>;
}
