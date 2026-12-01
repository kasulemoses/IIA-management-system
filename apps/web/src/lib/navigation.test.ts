import { describe, expect, it } from "vitest";

import { destinationFor, safeNext } from "./navigation";

describe("safeNext", () => {
  it("only allows same-site paths", () => {
    expect(safeNext("/staff/members")).toBe("/staff/members");
    expect(safeNext("//evil.example")).toBe("/staff");
    expect(safeNext("https://evil.example")).toBe("/staff");
  });
});

describe("destinationFor", () => {
  it("sends each kind of user to their own area", () => {
    expect(destinationFor("member", null)).toBe("/portal");
    expect(destinationFor("staff", null)).toBe("/staff");
    expect(destinationFor("member", "/staff/members")).toBe("/portal");
    expect(destinationFor("staff", "/portal/billing")).toBe("/staff");
    expect(destinationFor("member", "/portal/billing")).toBe("/portal/billing");
    expect(destinationFor("member", "/events/summit")).toBe("/events/summit");
    expect(destinationFor("member", "/staffroom")).toBe("/staffroom");
  });
});
