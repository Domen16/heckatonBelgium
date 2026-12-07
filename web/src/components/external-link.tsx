import { ExternalLink as Icon } from "lucide-react";
import { safeHttpUrl } from "@/lib/url";
import { cn } from "@/lib/utils";

/** A link that opens in a new tab, only for http(s) URLs; anything else is shown as plain text. */
export function ExternalLink({ href, children, className }: { href: string | null | undefined; children?: React.ReactNode; className?: string }) {
  const safe = safeHttpUrl(href);
  if (!safe) return <span className={className}>{children ?? href}</span>;
  return (
    <a href={safe} target="_blank" rel="noopener noreferrer" className={cn("inline-flex max-w-full items-center gap-1 break-all text-primary hover:underline", className)}>
      {children ?? href} <Icon className="size-3 shrink-0" aria-hidden />
    </a>
  );
}
