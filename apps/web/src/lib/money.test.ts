import { describe, expect, it } from "vitest";

import { formatMoney } from "./money";

describe("formatMoney", () => {
  it("formats whole shillings without decimals", () => {
    expect(formatMoney("1500000.00")).toBe("UGX 1,500,000");
  });
  it("keeps cents when present", () => {
    expect(formatMoney("10.50", "USD")).toBe("USD 10.50");
  });
  it("shows a dash for missing amounts", () => {
    expect(formatMoney(null)).toBe("—");
  });
});
