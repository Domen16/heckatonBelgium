import type { AgentsOverview } from "@/lib/api/models";
import { fmtMetric } from "@/lib/domain/agents";
import { cn } from "@/lib/utils";

function Tile({ label, value, sub, children }: { label: string; value: string; sub?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="rounded-lg border bg-card p-4 shadow-xs">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <p className="mt-1 text-2xl font-semibold tracking-tight tabular-nums">{value}</p>
      {children}
      {sub && <p className="mt-1 text-xs text-muted-foreground">{sub}</p>}
    </div>
  );
}

/** The four numbers an operator looks at first. */
export function KpiTiles({ o, windowLabel }: { o: AgentsOverview; windowLabel: string }) {
  const t = o.totals;
  const used = t.daily_budget_usd > 0 ? Math.min(1, t.today_usd / t.daily_budget_usd) : 0;
  const busy = o.agents.filter((a) => a.actions > 0).length;
  return (
    <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Tile label={`Actions, ${windowLabel}`} value={t.actions.toLocaleString("en-GB")} sub={`${busy} of ${o.agents.length} agents active`} />
      <Tile label="AI spend today (UTC)" value={fmtMetric(t.today_usd, "usd")} sub={`of the ${fmtMetric(t.daily_budget_usd, "usd")} daily budget · ${fmtMetric(t.cost_usd, "usd")} in the window`}>
        <div
          className="mt-2 h-1.5 overflow-hidden rounded-full bg-muted"
          role="meter"
          aria-label="Share of today's AI budget used"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(used * 100)}
        >
          <div className={cn("h-full rounded-full", used >= 0.8 ? "bg-warning" : "bg-primary")} style={{ width: `${Math.max(used * 100, used > 0 ? 2 : 0)}%` }} />
        </div>
      </Tile>
      <Tile
        label="Sentences the verifier supported"
        value={fmtMetric(t.supported_rate, "pct")}
        sub={`${t.sentences_judged.toLocaleString("en-GB")} judged, trap tests left out`}
      />
      <Tile
        label="Agents needing a look"
        value={String(t.needs_attention)}
        sub={t.needs_attention ? "errors, failures or many warnings" : "all quiet"}
      />
    </div>
  );
}
