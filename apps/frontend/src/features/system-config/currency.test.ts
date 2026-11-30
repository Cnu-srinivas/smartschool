import { describe, expect, it } from "vitest";

import { convertFromBase, formatConverted } from "./currency";

describe("convertFromBase", () => {
  it.each([
    ["100.00", "83.123456", 2, "8312.35"],
    ["1.005", "1", 2, "1.01"],
    ["2500.00", "0.0125", 3, "31.250"],
    ["999.99", "151.5", 0, "151498"],
    ["-10.00", "0.5", 2, "-5.00"],
    ["0.004", "1", 2, "0.00"],
    ["12", "2", 2, "24.00"],
  ])("%s x %s at %i decimals = %s", (amount, rate, places, expected) => {
    expect(convertFromBase(amount, rate, places)).toBe(expected);
  });

  it("rejects malformed input instead of guessing", () => {
    expect(convertFromBase("1e3", "1", 2)).toBeNull();
    expect(convertFromBase("10", "", 2)).toBeNull();
    expect(convertFromBase("10", "1", null)).toBeNull();
  });

  it("places the symbol", () => {
    expect(formatConverted("91.23", "€", "before")).toBe("€91.23");
    expect(formatConverted("91.23", "kr", "after")).toBe("91.23 kr");
  });
});
