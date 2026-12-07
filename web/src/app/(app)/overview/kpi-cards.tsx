import { BellRing, FileCheck2, TrendingUp, Zap, type LucideIcon } from "lucide-react";
import type { Overview } from "@/lib/api/models";
import { fmtNumber, fmtSpan } from "@/lib/domain/overview";
import { fmtDateTime } from "@/lib/format";
import { ToneBadge } from "@/components/tone-badge";
import { cn } from "@/lib/utils";

function Card({ icon: Icon, label, children }: { icon: LucideIcon; label: string; children: React.ReactNode }) {
  return (
    <div className="rounded-xl border bg-card p-4 shadow-xs">
      <p className="flex items-center gap-2 text-sm font-medium">
        <Icon className="size-4 text-primary" aria-hidden /> {label}
      </p>
      <div className="mt-2">{children}</div>
    </div>
  );
}

const SEV_ROWS = [
  { key: "major", label: "Major", cls: "bg-danger-soft text-danger" },
  { key: "notable", label: "Notable", cls: "bg-warning-soft text-warning" },
  { key: "info", label: "Info", cls: "bg-muted text-muted-foreground" },
] as const;

export function KpiCards({ k, windowLabel, previousLabel }: { k: Overview["kpis"]; windowLabel: string; previousLabel: string }) {
  const delta = k.price_events.count - k.price_events.previous;
  return (
    <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
      <Card icon={Zap} label="Peak imbalance price">
        {k.peak ? (
          <>
            <p className="text-2xl font-bold tracking-tight text-brand-strong tabular-nums">
              {fmtNumber(k.peak.value)} <span className="text-base font-semibold">€/MWh</span>
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              {k.peak.band ? fmtSpan(k.peak.band.from, k.peak.band.to) : fmtDateTime(k.peak.at)}
            </p>
          </>
        ) : (
          <p className="text-sm text-muted-foreground">No data</p>
        )}
      </Card>
      <Card icon={TrendingUp} label="Price events">
        <p className="flex items-center gap-2">
          <span className="text-2xl font-bold tabular-nums">{k.price_events.count}</span>
          {k.price_events.major > 0 && (
            <ToneBadge tone="danger" uppercase>
              {k.price_events.major} major
            </ToneBadge>
          )}
        </p>
        <p className="mt-1 text-xs text-muted-foreground">
          {delta === 0 ? "same as" : `${delta > 0 ? "+" : ""}${delta} vs.`} {previousLabel}
        </p>
      </Card>
      <Card icon={FileCheck2} label="Approved sources">
        <p className="text-2xl font-bold tabular-nums">{k.sources.count}</p>
        <p className="mt-1 truncate text-xs text-muted-foreground" title={k.sources.publishers.join(", ")}>
          {k.sources.publishers.join(" · ")}
        </p>
      </Card>
      <Card icon={BellRing} label={`Alerts (${windowLabel})`}>
        <div className="flex items-center gap-4">
          <span className="text-2xl font-bold tabular-nums">{k.alerts.count}</span>
          <dl className="ml-auto grid min-w-24 gap-0.5 text-xs">
            {SEV_ROWS.map((s) => (
              <div key={s.key} className={cn("flex justify-between gap-3 rounded px-1.5 py-px", s.cls)}>
                <dt>{s.label}</dt>
                <dd className="font-semibold tabular-nums">{k.alerts[s.key]}</dd>
              </div>
            ))}
          </dl>
        </div>
      </Card>
    </div>
  );
}
