import Link from "next/link";
import { BarChart3, CircleCheck } from "lucide-react";
import type { Overview } from "@/lib/api/models";

/** Plain sentences assembled from the alerts in the window (by code, not a model), each linked to its alert. */
export function KeyTakeaways({ items, label, alertHref }: { items: Overview["takeaways"]; label: string; alertHref: string }) {
  return (
    <section className="rounded-xl border bg-card shadow-xs">
      <div className="flex items-center gap-2 border-b px-4 py-3">
        <BarChart3 className="size-4 text-primary" aria-hidden />
        <h2 className="font-semibold">
          Key takeaways <span className="font-normal text-muted-foreground">({label})</span>
        </h2>
      </div>
      <ul className="space-y-3 px-4 py-3.5">
        {items.map((t) => (
          <li key={t.text} className="flex gap-2.5 text-sm">
            <CircleCheck className="mt-0.5 size-[1.1rem] shrink-0 fill-primary text-white dark:text-card" aria-hidden />
            {t.change_id ? (
              <Link href={alertHref.replace("{id}", String(t.change_id))} scroll={false} className="hover:text-brand-strong hover:underline">
                {t.text}
              </Link>
            ) : (
              <span>{t.text}</span>
            )}
          </li>
        ))}
      </ul>
      <p className="border-t px-4 py-2 text-[0.7rem] text-muted-foreground">Built from the alerts above by fixed rules; no AI text.</p>
    </section>
  );
}
