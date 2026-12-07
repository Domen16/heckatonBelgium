import { describe, expect, it } from "vitest";
import { periodKind } from "./digest";

describe("periodKind", () => {
  it("names the period by its length", () => {
    expect(periodKind("2026-12-04T00:00:00Z", "2026-12-05T00:00:00Z")).toBe("Daily");
    expect(periodKind("2026-11-28T00:00:00Z", "2026-12-05T00:00:00Z")).toBe("Weekly");
    expect(periodKind("2026-01-01T00:00:00Z", "2026-12-05T00:00:00Z")).toBe("All time");
  });
});
