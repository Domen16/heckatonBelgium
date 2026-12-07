import { describe, expect, it } from "vitest";
import { allowedActions, fourEyesBlocks } from "./sources";

const h = (new_status: "proposed" | "approved", actor: string) => ({ old_status: null, new_status, actor, reason: null, at: "2026-12-05T10:00:00Z" });

describe("allowedActions", () => {
  it("offers approve and reject on a proposed source to an approver", () => {
    expect(allowedActions("proposed", ["read", "propose", "approve"])).toEqual(["approve", "reject"]);
  });
  it("lets a proposer only send an approved source back", () => {
    expect(allowedActions("approved", ["read", "propose"])).toEqual(["reopen"]);
  });
  it("offers nothing to a viewer", () => {
    expect(allowedActions("proposed", ["read"])).toEqual([]);
  });
});

describe("fourEyesBlocks", () => {
  it("blocks whoever last proposed the source", () => {
    expect(fourEyesBlocks({ status: "proposed", history: [h("proposed", "ana")] }, "ana")).toBe(true);
  });
  it("does not block another approver", () => {
    expect(fourEyesBlocks({ status: "proposed", history: [h("proposed", "ana")] }, "chloe")).toBe(false);
  });
  it("uses the latest move to proposed", () => {
    const history = [h("proposed", "ana"), h("approved", "chloe"), h("proposed", "chloe")];
    expect(fourEyesBlocks({ status: "proposed", history }, "ana")).toBe(false);
  });
  it("never blocks when the source is not proposed", () => {
    expect(fourEyesBlocks({ status: "approved", history: [h("proposed", "ana")] }, "ana")).toBe(false);
  });
});
