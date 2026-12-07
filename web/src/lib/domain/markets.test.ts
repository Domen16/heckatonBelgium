import { describe, expect, it } from "vitest";
import type { IntelCard } from "@/lib/api/models";
import { groupByTheme, seriesFromCards, themeOf, zoneOf } from "./markets";

const card = (series: string, title: string, severity: IntelCard["severity"], at: string): IntelCard => ({
  id: `${series}${at}`, category: "market", kind: "market_flag", title, headline: null, trend: null, text: "", sources: [],
  happened_at: at, status: "verified", severity, tags: { topics: [], companies: [], products: [] }, ask_prompt: null, ref: { series },
});

describe("markets", () => {
  it("knows themes and zones from the key", () => {
    expect(themeOf("gi_be_price_da")).toBe("Prices");
    expect(themeOf("gi_fcr_cb_price")).toBe("Prices");
    expect(themeOf("gi_be_imbalance_ace")).toBe("Balancing");
    expect(themeOf("gi_be_wind_forecast_da")).toBe("Wind & solar");
    expect(themeOf("gi_be_gen_wind_onshore")).toBe("Generation");
    expect(themeOf("gi_fr_outage_nuclear")).toBe("Outages");
    expect(themeOf("gi_be_flow_france")).toBe("Cross-border flows");
    expect(zoneOf("gi_de_lu_gen_gas")).toBe("DE-LU");
    expect(zoneOf("gi_be_flow_france")).toBe("BE");
    expect(zoneOf("gi_fcr_cb_price")).toBe("Cross-border");
  });
  it("makes one row per series with the newest card and worst severity", () => {
    const rows = seriesFromCards([
      card("gi_be_price_da", "Day-ahead price, Belgium: calm day", "info", "2026-12-06"),
      card("gi_be_price_da", "Day-ahead price, Belgium: high anomaly", "major", "2026-12-04"),
      card("gi_fr_price_da", "Day-ahead price, France: calm day", "info", "2026-12-06"),
    ]);
    const be = rows.find((r) => r.key === "gi_be_price_da")!;
    expect([be.name, be.worst, be.flagged, be.latest.happened_at]).toEqual(["Day-ahead price, Belgium", "major", 1, "2026-12-06"]);
    expect(groupByTheme(rows)[0].rows.map((r) => r.zone)).toEqual(["BE", "FR"]);
  });
});
