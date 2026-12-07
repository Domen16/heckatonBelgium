import { describe, expect, it } from "vitest";
import { alertTitle, fmtSpan, fmtValue, niceTicks, tickerChange } from "./overview";

describe("alertTitle", () => {
  it("names price alerts by their rule", () => {
    expect(alertTitle({ rule: "price_spike", title: null, summary: "Imbalance price spike: peak 780.8" })).toBe("Imbalance price spike");
  });
  it("uses a document's title", () => {
    expect(alertTitle({ rule: "new_document", title: "CREG decision on aFRR", summary: "x" })).toBe("CREG decision on aFRR");
  });
  it("falls back to the summary's first clause", () => {
    expect(alertTitle({ rule: "graph_fact", title: null, summary: "E-Control fines a BSP: €150,000. More text" })).toBe("E-Control fines a BSP");
  });
});

describe("fmtValue", () => {
  it("writes prices with the euro sign", () => {
    expect(fmtValue(780.8, "EUR/MWh")).toBe("780.8 €/MWh");
    expect(fmtValue(432.161, "EUR/MWh")).toBe("432.16 €/MWh");
  });
  it("writes money amounts as money", () => {
    expect(fmtValue(150000, "EUR")).toBe("€150,000");
  });
  it("is empty without a value", () => {
    expect(fmtValue(null, "EUR/MWh")).toBe("");
  });
});

describe("tickerChange", () => {
  it("gives prices a percentage", () => {
    expect(tickerChange({ value: 252.63, previous: 268.73, unit: "EUR/MWh" })).toEqual({ text: "-6.0%", dir: "down" });
  });
  it("gives MW a plain difference, since a percentage across zero means nothing", () => {
    expect(tickerChange({ value: 63.1, previous: -0.7, unit: "MW" })).toEqual({ text: "+63.8 MW", dir: "up" });
  });
  it("says nothing without a previous value", () => {
    expect(tickerChange({ value: 1, previous: null, unit: "MW" })).toBeNull();
  });
});

describe("niceTicks", () => {
  it("covers the range with round steps", () => {
    expect(niceTicks(0, 780.8, 8)).toEqual([0, 100, 200, 300, 400, 500, 600, 700, 800]);
  });
  it("handles negative prices", () => {
    const t = niceTicks(-1000, 400, 5);
    expect(t[0]).toBeLessThanOrEqual(-1000);
    expect(t.at(-1)).toBeGreaterThanOrEqual(400);
  });
});

describe("fmtSpan", () => {
  it("shows one day's hours once", () => {
    expect(fmtSpan("2026-12-03T09:45:00Z", "2026-12-03T19:00:00Z")).toBe("03 Dec, 09:45–19:00 UTC");
  });
  it("shows a whole day as the date", () => {
    expect(fmtSpan("2026-12-03T00:00:00Z", "2026-12-04T00:00:00Z")).toBe("03 Dec");
  });
  it("shows a date-only alert with its year", () => {
    expect(fmtSpan("2026-11-13T00:00:00Z", null)).toBe("13 Nov 2026");
  });
});
