import Link from "next/link";
import { ExternalLink, Sparkles } from "lucide-react";
import type { IntelCard } from "@/lib/api/models";
import { SeverityBadge } from "@/components/severity-badge";
import { ToneBadge } from "@/components/tone-badge";
import { askHref } from "@/lib/areas";
import { fixMojibake } from "@/lib/text";
import { fmtDate } from "@/lib/format";
import { safeHttpUrl } from "@/lib/url";

/** One intel card: what happened (headline first), the short text, its sources and dates, and a question to ask. */
export function IntelCardItem({ c, canAsk, href }: { c: IntelCard; canAsk: boolean; href?: string }) {
  const title = fixMojibake(c.title);
  return (
    <li className="rounded-lg border bg-card p-3.5 shadow-xs">
      <div className="flex flex-wrap items-center gap-2">
        <SeverityBadge severity={c.severity} />
        {c.status !== "verified" && <ToneBadge tone="warning">{c.status}</ToneBadge>}
        {c.headline && <span className="text-sm font-semibold">{c.headline}</span>}
        {c.happened_at && <span className="ml-auto text-xs text-muted-foreground">{fmtDate(c.happened_at)}</span>}
      </div>
      <p className="mt-1.5 text-sm leading-snug font-medium">
        {href ? (
          <Link href={href} className="hover:text-primary hover:underline">
            {title}
          </Link>
        ) : (
          title
        )}
      </p>
      {c.text && <p className="mt-1 line-clamp-3 text-sm text-muted-foreground">{fixMojibake(c.text)}</p>}
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
        {c.sources.slice(0, 3).map((s, i) => {
          const u = safeHttpUrl(s.url);
          const label = `${s.publisher}${s.published_at ? ` · ${fmtDate(s.published_at)}` : ""}`;
          return u ? (
            <a key={i} href={u} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-muted-foreground hover:text-primary">
              {label} <ExternalLink className="size-3" aria-hidden />
            </a>
          ) : (
            <span key={i} className="text-muted-foreground">
              {label}
            </span>
          );
        })}
        {canAsk && c.ask_prompt && (
          <Link href={askHref(c.ask_prompt)} className="ml-auto inline-flex items-center gap-1 text-primary hover:underline">
            <Sparkles className="size-3" aria-hidden /> Ask
          </Link>
        )}
      </div>
    </li>
  );
}
