import { Suspense } from "react";
import type { WidgetType } from "@/lib/api/persona-models";
import { Skeleton } from "@/components/ui/skeleton";
import { WIDE } from "@/lib/domain/personas";
import { cn } from "@/lib/utils";
import { AnomaliesWidget, CompareWidget, DataQualityWidget, GridMixWidget, MetricsWidget, OutagesWidget } from "./data-widgets";
import { AlertsWidget, ConsultationsWidget, IntelWidget, StakeholdersWidget, StrategyWidget, TechnologyWidget, TopicDocsWidget } from "./intel-widgets";
import { BriefingWidget, CompaniesWidget, MeetingBriefsWidget, QuestionsWidget, UnavailableWidget } from "./role-widgets";
import type { WidgetProps } from "./widget-shell";

/**
 * Widget type -> component. The ONLY place that knows the widget types; which widgets a person sees, in what order
 * and with which params comes from the persona registry (common/personas.json) or their own saved layout.
 */
const WIDGETS: Record<WidgetType, (p: WidgetProps) => React.ReactNode | Promise<React.ReactNode>> = {
  metrics: MetricsWidget,
  data_quality: DataQualityWidget,
  anomalies: AnomaliesWidget,
  compare: CompareWidget,
  intel: IntelWidget,
  alerts: AlertsWidget,
  topic_docs: TopicDocsWidget,
  outages: OutagesWidget,
  gridmix: GridMixWidget,
  stakeholders: StakeholdersWidget,
  companies: CompaniesWidget,
  meeting_briefs: MeetingBriefsWidget,
  strategy: StrategyWidget,
  consultations: ConsultationsWidget,
  technology: TechnologyWidget,
  questions: QuestionsWidget,
  briefing: BriefingWidget,
  unavailable: UnavailableWidget,
};

function WidgetSkeleton({ title }: { title: string }) {
  return (
    <div className="h-full rounded-lg border bg-card p-4 shadow-xs" aria-busy="true" aria-label={`Loading ${title}`}>
      <p className="text-sm font-semibold">{title}</p>
      <Skeleton className="mt-3 h-4 w-3/4" />
      <Skeleton className="mt-2 h-4 w-1/2" />
      <Skeleton className="mt-2 h-16 w-full" />
    </div>
  );
}

/** Every visible widget of the workspace, each streamed on its own so a slow one never blocks the rest. */
export function WorkspaceGrid(props: Omit<WidgetProps, "widget">) {
  const visible = props.workspace.widgets.filter((w) => !w.hidden);
  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      {visible.map((w) => {
        const Widget = WIDGETS[w.type];
        if (!Widget) return null;
        return (
          <div key={w.id} className={cn("min-w-0", WIDE.has(w.type) && "lg:col-span-2")}>
            <Suspense fallback={<WidgetSkeleton title={w.title} />}>
              <Widget {...props} widget={w} />
            </Suspense>
          </div>
        );
      })}
    </div>
  );
}
