import { describe, expect, it } from "vitest";
import type { Citation, Sentence } from "@/lib/api/models";
import { chipFromCitation, markForRemoved, markForSentence, stripCitations } from "./evidence";

const cite: Citation = { type: "claim", id: 1, publisher: "Elia", url: null, label: "price", happened_at: "2026-12-03T10:00:00Z", published_at: "2026-12-03T11:00:00Z" };
const sentence = (over: Partial<Sentence>): Sentence => ({ text: "x", section: null, citations: [cite], code_check: null, verification: null, ...over });

describe("stripCitations", () => {
  it("removes markers and the space before punctuation", () => {
    expect(stripCitations("Price hit 512 EUR/MWh [claim:617]. CREG said so [doc:12].")).toBe("Price hit 512 EUR/MWh. CREG said so.");
  });
});

describe("chipFromCitation", () => {
  it("dates data values by when they happened", () => {
    expect(chipFromCitation(cite).date).toBe("2026-12-03T10:00:00Z");
  });
  it("dates documents by when they were published", () => {
    expect(chipFromCitation({ ...cite, type: "doc" }).date).toBe("2026-12-03T11:00:00Z");
  });
});

describe("markForSentence", () => {
  it("uses the verifier's verdict", () => {
    const m = markForSentence(sentence({ verification: { verdict: "partly", reason: "r", model: "m" }, code_check: { ok: true } }));
    expect(m).toMatchObject({ kind: "partly", checkedBy: "m", codeCheck: "passed" });
  });
  it("marks a cited sentence without a verdict as unverified", () => {
    expect(markForSentence(sentence({}))?.kind).toBe("unverified");
  });
  it("gives an uncited sentence no mark", () => {
    expect(markForSentence(sentence({ citations: [] }))).toBeNull();
  });
});

describe("markForRemoved", () => {
  it("names who removed it and drops the 'verifier:' prefix", () => {
    expect(markForRemoved({ text: "t", reason: "verifier: not in source", removed_by: "verifier" })).toMatchObject({
      kind: "removed",
      reason: "not in source",
      checkedBy: "the verifier model",
    });
  });
});
