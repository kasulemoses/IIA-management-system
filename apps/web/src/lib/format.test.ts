import { describe, expect, it } from "vitest";

import { isoToKampalaLocal, kampalaLocalToIso } from "./format";

describe("Kampala time helpers", () => {
  it("converts a UTC instant to Kampala local input value", () => {
    expect(isoToKampalaLocal("2027-05-05T05:30:00Z")).toBe("2027-05-05T08:30");
  });
  it("round-trips a local value", () => {
    const iso = kampalaLocalToIso("2027-05-05T08:30");
    expect(iso).toBe("2027-05-05T08:30:00+03:00");
    expect(isoToKampalaLocal(iso)).toBe("2027-05-05T08:30");
  });
});
