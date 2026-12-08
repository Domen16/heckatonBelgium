import { describe, expect, it } from "vitest";
import { byDepartment, firstSource, recKey, sortRecs } from "./reports";

describe("reports", () => {
  it("puts supported open work first and unsupported last", () => {
    const recs = [
      { id: 1, status: "done" as const, supported: true, department: "A" },
      { id: 2, status: "open" as const, supported: false, department: "A" },
      { id: 3, status: "in_progress" as const, supported: true, department: "B" },
      { id: 4, status: "open" as const, supported: true, department: "A" },
    ];
    expect(sortRecs(recs).map((r) => r.id)).toEqual([3, 4, 1, 2]);
  });
  it("groups by department in order", () => {
    const g = byDepartment([{ department: "B" }, { department: "A" }, { department: "B" }]);
    expect(g.map(([d, xs]) => [d, xs.length])).toEqual([["B", 2], ["A", 1]]);
  });
  it("matches a cited suggestion to its register entry", () => {
    expect(recKey("Procurement", "Review HVDC timelines [card:infrastructure:notice:2].")).toBe(recKey("procurement", "Review HVDC timelines."));
    expect(recKey("Finance", "Review HVDC timelines")).not.toBe(recKey("Procurement", "Review HVDC timelines"));
  });
  it("finds the first source with a link", () => {
    expect(firstSource({ sources: [{ publisher: "x" }, { publisher: "CREG", url: "https://creg.be" }] })?.publisher).toBe("CREG");
    expect(firstSource({ sources: [] })).toBeNull();
  });
});
