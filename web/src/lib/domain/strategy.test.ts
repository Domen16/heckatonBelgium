import { describe, expect, it } from "vitest";
import { evidenceAnchor, splitCards, stripCards } from "./strategy";

describe("strategy citations", () => {
  const order = ["regulatory:consultation:1", "market:flag:39"];

  it("numbers cited cards by their place in the evidence list", () => {
    const parts = splitCards("May raise costs [card:market:flag:39][card:regulatory:consultation:1].", order);
    expect(parts).toEqual([
      { text: "May raise costs " },
      { card: "market:flag:39", n: 2 },
      { card: "regulatory:consultation:1", n: 1 },
      { text: "." },
    ]);
  });

  it("marks a card that is not in the evidence list with 0, never a wrong number", () => {
    expect(splitCards("x [card:news:story:9]", order)).toEqual([{ text: "x " }, { card: "news:story:9", n: 0 }]);
  });

  it("handles empty text", () => {
    expect(splitCards(null, order)).toEqual([]);
    expect(stripCards(undefined)).toBe("");
  });

  it("strips markers for list views", () => {
    expect(stripCards("Could matter [card:a:1] for planning [card:b:2].")).toBe("Could matter for planning.");
  });

  it("makes safe anchor ids", () => {
    expect(evidenceAnchor("market:flag:39")).toBe("ev-market-flag-39");
  });
});
