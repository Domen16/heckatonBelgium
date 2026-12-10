import { Suspense } from "react";
import type { WidgetType } from "@/lib/api/persona-models";
import { Skeleton } from "@/components/ui/skeleton";
import { WIDE } from "@/lib/domain/personas";
import { AnomaliesWidget, CompareWidget, DataQualityWidget, GridMixWidget, MetricsWidget, OutagesWidget } from "./data-widgets";
import { AlertsWidget, ConsultationsWidget, IntelWidget, StakeholdersWidget, StrategyWidget, TechnologyWidget, TopicDocsWidget } from "./intel-widgets";
import { BriefingWidget, CompaniesWidget, MeetingBriefsWidget, QuestionsWidget, UnavailableWidget } from "./role-widgets";
import { AssessmentsWidget, CapacityWidget, MeetingsWidget } from "./plan-widgets";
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
  meetings: MeetingsWidget,
  capacity: CapacityWidget,
  assessments: AssessmentsWidget,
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

/** Widgets that read well in either column. */
const FLEX: ReadonlySet<string> = new Set(["stakeholders", "briefing", "questions"]);
/** Rough rendered height of each widget, in "list rows", to balance the two columns. */
const HEIGHT: Partial<Record<WidgetType, number>> = {
  metrics: 3, capacity: 6, compare: 2, anomalies: 4, intel: 6, stakeholders: 3, briefing: 1, meetings: 1,
  companies: 5, consultations: 2, strategy: 3, alerts: 4, questions: 3, unavailable: 4, outages: 4, gridmix: 3, assessments: 1,
};
const height = (t: WidgetType) => HEIGHT[t] ?? 2;

function Slot(props: Omit<WidgetProps, "widget"> & { w: WidgetProps["widget"] }) {
  const { w, ...rest } = props;
  const Widget = WIDGETS[w.type];
  if (!Widget) return null;
  return (
    <div className="min-w-0">
      <Suspense fallback={<WidgetSkeleton title={w.title} />}>
        <Widget {...rest} widget={w} />
      </Suspense>
    </div>
  );
}

/**
 * Every visible widget of the workspace, each streamed on its own so a slow one never blocks the rest.
 * Desktop dashboard: wide widgets (numbers, charts, ranked lists) stack in the main column, the compact ones
 * (lists, outages, questions) in a side rail. Two independent stacks, so a tall widget never leaves a hole
 * next to it. The persona's order is kept inside each column.
 */
export function WorkspaceGrid(props: Omit<WidgetProps, "widget">) {
  const visible = props.workspace.widgets.filter((w) => !w.hidden && WIDGETS[w.type]);
  // Wide widgets take the main column (FLEX ones may move). The rest go, in the persona's order, to whichever
  // column is shorter so far (rough heights), so neither column ends with a long empty stretch.
  const main = visible.filter((w) => WIDE.has(w.type) && !FLEX.has(w.type));
  const side: typeof visible = [];
  let mainH = main.reduce((n, w) => n + height(w.type), 0);
  let sideH = 0;
  for (const w of visible) {
    if (main.includes(w)) continue;
    if (sideH <= mainH) {
      side.push(w);
      sideH += height(w.type);
    } else {
      main.push(w);
      mainH += height(w.type);
    }
  }
  main.sort((a, b) => visible.indexOf(a) - visible.indexOf(b));
  return (
    <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_26rem] 2xl:grid-cols-[minmax(0,1fr)_30rem]">
      <div className="min-w-0 space-y-4">
        {main.map((w) => (
          <Slot key={w.id} {...props} w={w} />
        ))}
      </div>
      <div className="min-w-0 space-y-4">
        {side.map((w) => (
          <Slot key={w.id} {...props} w={w} />
        ))}
      </div>
    </div>
  );
}
