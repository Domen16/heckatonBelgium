/** GET /live and /live/catalogue (Grid Intel's live balancing data, relayed read-only), and Ask's chart blocks. */

export interface LiveSeriesInfo {
  id: string;
  /** line = drawn in colour; band = a shaded typical range (p10 / p90); ref = dashed reference (projection, median) */
  role: "line" | "band" | "ref";
  name: string;
  unit: string;
  description?: string;
  last_ts?: string | null;
}

export interface LivePanel {
  key: string;
  title: string;
  unit: string;
  note: string;
  series: LiveSeriesInfo[];
}

export interface LiveCatalogue {
  panels: LivePanel[];
  source: string;
  public_url: string;
}

export interface LiveAlert {
  id: number;
  rule: string;
  severity: string;
  title: string;
  ts_start: string;
  ts_end: string | null;
  series_id: string | null;
  link: string;
}

export interface LiveData {
  now: string;
  minutes: number;
  bucket_seconds: number | null;
  /** t in epoch seconds */
  series: Record<string, { t: number[]; v: number[] }>;
  latest: Record<string, { ts: string; value: number; quality: string | null }>;
  alerts: LiveAlert[];
}

/** One drawn point of an Ask chart (quarter-hour / hour / day); every one traces to an approved claim. */
export interface ChartPoint {
  t: string;
  value: number;
  min?: number;
  max?: number;
  n?: number;
  claim_id?: number;
}

export interface ChartBlock {
  type: "chart";
  id: number;
  spec: {
    chart_type: "line" | "daily_bars" | "distribution" | "day_comparison";
    series: string[];
    labels: Record<string, string>;
    start: string;
    end: string;
    aggregation: string;
    title: string;
    y: { series: string; unit: string }[];
  };
  /** line / daily_bars: points; distribution: bins; day_comparison: points per day */
  data: Record<string, ChartPoint[] | { from: number; to: number; count: number }[] | Record<string, (ChartPoint & { time_of_day: string })[]>>;
  markers: { kind: "alert" | "document"; from: string; to: string | null; label: string; severity?: string; url?: string }[];
  sources: { id: number; publisher: string; url: string; title: string }[];
  summary: Record<string, { label: string; unit: string; points: number; min: number; min_at: string; max: number; max_at: string; avg: number }>;
}

export interface TableBlock {
  type: "table";
  chart_id: number;
  columns: string[];
  rows: Record<string, unknown>[];
}

export type AskBlock = ChartBlock | TableBlock | { type: "text" };
