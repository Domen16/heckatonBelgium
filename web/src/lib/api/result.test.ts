import { describe, expect, it } from "vitest";
import { explainBudget, fail, ok } from "./result";

describe("explainBudget", () => {
  it("explains a 429 in plain words", () => {
    const r = explainBudget(fail(429, "budget reached"), "answers");
    expect(!r.ok && r.message).toMatch(/^Today's AI budget is used up, so no new answers/);
  });
  it("leaves other results alone", () => {
    expect(explainBudget(ok(1), "answers")).toEqual(ok(1));
    expect(explainBudget(fail(403, "no"), "answers")).toEqual(fail(403, "no"));
  });
});
