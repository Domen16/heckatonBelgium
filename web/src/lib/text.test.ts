import { describe, expect, it } from "vitest";
import { fixMojibake } from "./text";

describe("fixMojibake", () => {
  it("repairs UTF-8 read as Windows-1252", () => {
    expect(fixMojibake("Projet de dÃ©cision")).toBe("Projet de décision");
    expect(fixMojibake("Belgium â€“ Transformer substation")).toBe("Belgium – Transformer substation");
    expect(fixMojibake("dâ€™AchÃªne")).toBe("d’Achêne");
  });
  it("leaves correct text alone", () => {
    expect(fixMojibake("Règlement équilibrage – €")).toBe("Règlement équilibrage – €");
    expect(fixMojibake("Ångström")).toBe("Ångström");
    expect(fixMojibake(null)).toBe(null);
  });
});
