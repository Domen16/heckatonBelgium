import { describe, expect, it } from "vitest";
import { safeHttpUrl } from "./url";

describe("safeHttpUrl", () => {
  it("accepts http and https", () => {
    expect(safeHttpUrl("https://www.creg.be/en")).toBe("https://www.creg.be/en");
  });
  it("refuses script and data URLs", () => {
    expect(safeHttpUrl("javascript:alert(1)")).toBeNull();
    expect(safeHttpUrl("data:text/html,x")).toBeNull();
  });
  it("refuses empty and relative values", () => {
    expect(safeHttpUrl(null)).toBeNull();
    expect(safeHttpUrl("/sources")).toBeNull();
  });
});
