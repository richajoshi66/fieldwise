import { expect, it } from "vitest";
import { count, percent, seconds, sentence, shown } from "./format";

it("formats percentages, counts and durations for people", () => {
  expect(percent(0.9346, 2)).toBe("93.46%");
  expect(percent(1)).toBe("100.0%");
  expect(count(1, "field")).toBe("1 field");
  expect(count(1200, "field")).toBe("1,200 fields");
  expect(seconds(null)).toBe("—");
  expect(seconds(4.25)).toBe("4.3 s");
  expect(seconds(75)).toBe("1 min 15 s");
});

it("never shows an absent field as an empty string", () => {
  expect(shown(null)).toBe("Not printed");
  expect(shown("")).toBe("");
  expect(sentence("items_sum")).toBe("Items sum");
});
