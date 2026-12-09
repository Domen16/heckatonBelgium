import { describe, expect, it } from "vitest";
import type { WorkspaceWidget } from "@/lib/api/persona-models";
import { fmtValue, formFromPersona, layoutBody, moveWidget, numberParam, setHidden, stringList, switchPersona, toggle } from "./personas";

const me = { key: "market_engineer", markets: ["balancing_energy"], countries: ["BE", "NL"], products: ["aFRR"], topics: ["balancing"], technologies: ["storage"] };
const ma = { key: "market_analyst", markets: ["day_ahead"], countries: ["BE", "EU"], products: ["day-ahead"], topics: ["generation"], technologies: ["solar"] };

describe("formFromPersona", () => {
  it("starts from the persona's defaults and follows no company", () => {
    const f = formFromPersona(me);
    expect(f.persona).toBe("market_engineer");
    expect(f.countries).toEqual(["BE", "NL"]);
    expect(f.companies).toEqual([]);
    expect(f.create_alerts).toBe(true);
  });
  it("copies the arrays (editing the form never edits the registry)", () => {
    const f = formFromPersona(me);
    f.countries.push("FR");
    expect(me.countries).toEqual(["BE", "NL"]);
  });
});

describe("switchPersona", () => {
  it("takes the new defaults where the user kept the old ones", () => {
    const f = switchPersona(formFromPersona(me), me, ma);
    expect(f.persona).toBe("market_analyst");
    expect(f.markets).toEqual(["day_ahead"]);
    expect(f.technologies).toEqual(["solar"]);
  });
  it("keeps what the user chose themselves, and their companies", () => {
    const start = { ...formFromPersona(me), countries: ["BE"], companies: [5] };
    const f = switchPersona(start, me, ma);
    expect(f.countries).toEqual(["BE"]);
    expect(f.companies).toEqual([5]);
    expect(f.products).toEqual(["day-ahead"]);
  });
});

describe("layout editing", () => {
  const w = (id: string): WorkspaceWidget => ({ id, type: "metrics", title: id, description: "", params: {}, hidden: false });
  it("moves a widget and ignores moves past either end", () => {
    const l = [w("a"), w("b"), w("c")];
    expect(moveWidget(l, 0, 1).map((x) => x.id)).toEqual(["b", "a", "c"]);
    expect(moveWidget(l, 0, -1)).toBe(l);
    expect(moveWidget(l, 2, 1)).toBe(l);
  });
  it("hides one widget and sends only what the API takes", () => {
    const l = setHidden([w("a"), w("b")], 1, true);
    expect(l[1].hidden).toBe(true);
    expect(layoutBody(l)[1]).toEqual({ type: "metrics", title: "b", params: {}, hidden: true });
  });
});

describe("params and formatting", () => {
  it("reads registry params defensively", () => {
    expect(stringList({ metrics: ["a", 1, "b"] }, "metrics")).toEqual(["a", "b"]);
    expect(stringList({}, "metrics")).toEqual([]);
    expect(numberParam({ limit: "6" }, "limit", 4)).toBe(4);
    expect(numberParam({ limit: 6 }, "limit", 4)).toBe(6);
  });
  it("toggles a choice", () => {
    expect(toggle(["BE"], "NL")).toEqual(["BE", "NL"]);
    expect(toggle(["BE", "NL"], "BE")).toEqual(["NL"]);
  });
  it("formats values for tiles", () => {
    expect(fmtValue(null)).toBe("–");
    expect(fmtValue(13214.75)).toBe("13,215");
    expect(fmtValue(-30.072)).toBe("-30.1");
    expect(fmtValue(6.423)).toBe("6.42");
  });
});
