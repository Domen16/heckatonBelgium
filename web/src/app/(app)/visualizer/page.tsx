import type { Metadata } from "next";
import { Sparkles } from "lucide-react";
import { api, can, getMe, toResult, unwrap } from "@/lib/api/server";
import type { LiveCatalogue, LiveData } from "@/lib/api/live-models";
import { PageHeader } from "@/components/page-header";
import { Panel } from "@/components/panel";
import { ErrorPanel } from "@/components/error-panel";
import { LiveBoard } from "./live-board";
import { DrawBox } from "./draw-box";

export const metadata: Metadata = { title: "Visualizer" };

const DEFAULT_PANELS = ["balance", "reserves", "mfrr", "price"];

/** Live balancing charts (Grid Intel via GET /live) and charts the Ask agent draws on request. */
export default async function VisualizerPage() {
  const me = await getMe();
  const [catalogue, initial] = await Promise.all([
    toResult(() => unwrap<LiveCatalogue>(api().GET("/live/catalogue"))),
    toResult(() => unwrap<LiveData>(api().GET("/live", { params: { query: { panels: DEFAULT_PANELS.join(","), minutes: 180 } } }))),
  ]);

  return (
    <div data-full>
      <PageHeader
        title="Visualizer"
        description="Live balancing data from Elia and ENTSO-E with Grid Intel's calculations, and charts the agent draws when you ask."
      />
      <div className="space-y-6">
        {can(me, "ask") && (
          <Panel title="Ask for a chart" icon={Sparkles} hint="The agent chooses what to draw; every point is an approved value with its source. Quarter-hour data and longer.">
            <DrawBox />
          </Panel>
        )}
        {catalogue.ok ? (
          <LiveBoard catalogue={catalogue.data} initial={initial.ok ? initial.data : null} initialPanels={DEFAULT_PANELS} />
        ) : (
          <ErrorPanel title="Live data unavailable" message={catalogue.message} />
        )}
      </div>
    </div>
  );
}
