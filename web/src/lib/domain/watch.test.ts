import { describe, expect, it } from "vitest";
import type { WatchTemplate } from "@/lib/api/models";
import { formFromTemplate, parseOverrides, toWatchBody } from "./watch";

const tpl: WatchTemplate = {
  key: "afrr",
  name: "aFRR",
  description: null,
  topics: ["aFRR"],
  publishers: ["CREG"],
  products: [],
  regions: ["BE"],
  rules: ["price_spike"],
  overrides: { price_above: 400 },
  min_severity: "notable",
};

describe("formFromTemplate", () => {
  it("fills the form from a template and keeps the typed name", () => {
    const f = formFromTemplate(tpl, "Mine");
    expect(f).toMatchObject({ name: "Mine", template: "afrr", topics: ["aFRR"], channel: "feed", timing: "instant" });
    expect(f.overrides).toEqual({ price_above: "400", price_below: "", imbalance_above: "" });
  });
  it("gives a blank form for no template", () => {
    expect(formFromTemplate(null)).toMatchObject({ template: null, rules: [], min_severity: "notable" });
  });
});

describe("parseOverrides", () => {
  it("sends only filled-in numbers", () => {
    expect(parseOverrides({ price_above: " 400 ", price_below: "", imbalance_above: "abc" })).toEqual({ price_above: 400 });
  });
  it("keeps zero and negative thresholds", () => {
    expect(parseOverrides({ price_above: "", price_below: "-50", imbalance_above: "0" })).toEqual({ price_below: -50, imbalance_above: 0 });
  });
});

describe("toWatchBody", () => {
  it("trims the name and converts thresholds", () => {
    const body = toWatchBody({ ...formFromTemplate(tpl), name: "  My watch " });
    expect(body.name).toBe("My watch");
    expect(body.overrides).toEqual({ price_above: 400 });
    expect(body).not.toHaveProperty("template");
  });
});
