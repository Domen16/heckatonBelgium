import { describe, expect, it } from "vitest";
import { hitHref, splitHighlights } from "./wiki-links";

describe("splitHighlights", () => {
  it("splits marked words", () => {
    expect(splitHighlights("the [[CREG]] decided [[tariffs]].")).toEqual([
      { text: "the ", hit: false },
      { text: "CREG", hit: true },
      { text: " decided ", hit: false },
      { text: "tariffs", hit: true },
      { text: ".", hit: false },
    ]);
  });
  it("handles empty input", () => expect(splitHighlights(null)).toEqual([]));
});

describe("hitHref", () => {
  it("routes each type, tech to its document", () => {
    const h = { id: "7", sub: null, title: "", meta: null, date: null, snippet: null, score: 1 };
    expect(hitHref({ ...h, type: "topic", id: "a/b" })).toBe("/wiki/topic/a%2Fb");
    expect(hitHref({ ...h, type: "tech", source_id: 53 })).toBe("/wiki/doc/53");
    expect(hitHref({ ...h, type: "entity" })).toBe("/wiki/7");
  });
});
