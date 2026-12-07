import { describe, expect, it } from "vitest";
import { AGENT_INFO, bucketLabel, eventHref, fmtMetric, fmtTokens, heatLevel, isAgentKey, STAGES } from "./agents";

describe("agent catalogue", () => {
  it("puts every agent in a known stage", () => {
    const stages = new Set(STAGES.map((s) => s.key));
    for (const a of Object.values(AGENT_INFO)) expect(stages.has(a.stage)).toBe(true);
  });
  it("recognises agent keys only", () => {
    expect(isAgentKey("verifier")).toBe(true);
    expect(isAgentKey("toString")).toBe(false);
    expect(isAgentKey("nope")).toBe(false);
  });
});

describe("eventHref", () => {
  it("opens the run trace for a model call", () => {
    expect(eventHref({ run_id: "abc", ref: null })).toBe("/agents/runs/abc");
  });
  it("opens the source for collector and onboarding actions", () => {
    expect(eventHref({ run_id: null, ref: { type: "source", id: 12 } })).toBe("/sources/12");
  });
  it("has nowhere to go for a delivery", () => {
    expect(eventHref({ run_id: null, ref: null })).toBeNull();
  });
});

describe("heatLevel", () => {
  it("is empty for no actions and full for the busiest cell", () => {
    expect(heatLevel(0, 10)).toBe(0);
    expect(heatLevel(10, 10)).toBeCloseTo(1);
  });
  it("keeps a single action visible next to a busy cell", () => {
    expect(heatLevel(1, 400)).toBeGreaterThan(0.18);
  });
});

describe("formatting", () => {
  it("labels hour buckets with the day and the UTC range", () => {
    expect(bucketLabel("2026-12-05T00:00:00Z", 3, 14400)).toBe("05 Dec, 12:00–16:00 UTC");
  });
  it("labels day buckets with the day only", () => {
    expect(bucketLabel("2026-12-05T00:00:00Z", 1, 86400)).toBe("06 Dec");
  });
  it("formats metrics by unit", () => {
    expect(fmtMetric(0.854, "pct")).toBe("85.4%");
    expect(fmtMetric(0.00023, "usd")).toBe("$0.00023");
    expect(fmtMetric(null, "count")).toBe("–");
    expect(fmtTokens(3069)).toBe("3.1k");
  });
});
