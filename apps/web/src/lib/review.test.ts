import { describe, expect, it } from "vitest";
import type { Field } from "../api/schemas";
import { clamp, firstFocus, isTyping, nextOpen } from "./review";

function field(name: string, status: Field["status"]): Field {
  return {
    name,
    label: name,
    kind: "amount",
    value: "1.00",
    extracted_value: "1.00",
    confidence: 0.5,
    status,
    version: 1,
    signals: {
      present: true,
      agrees: true,
      grounded: true,
      validator: "pass",
      page_readable: true,
    },
    provenance: null,
    answer_key: null,
    matches_answer_key: null,
  };
}

const fields = [
  field("a", "auto_accepted"),
  field("b", "needs_review"),
  field("c", "confirmed"),
  field("d", "needs_review"),
];

describe("nextOpen", () => {
  it("finds the next field that needs review, wrapping round", () => {
    expect(nextOpen(fields, 0)).toBe(1);
    expect(nextOpen(fields, 1)).toBe(3);
    expect(nextOpen(fields, 3)).toBe(1);
  });

  it("returns null when nothing is left", () => {
    expect(nextOpen([field("a", "confirmed"), field("b", "auto_accepted")], 0)).toBeNull();
    expect(nextOpen([], 0)).toBeNull();
  });
});

it("starts review on the first doubtful field, or the first field", () => {
  expect(firstFocus(fields)).toBe(1);
  expect(firstFocus([field("a", "auto_accepted")])).toBe(0);
});

it("keeps an index inside the list", () => {
  expect(clamp(-1, 4)).toBe(0);
  expect(clamp(9, 4)).toBe(3);
});

it("leaves keys alone while the reviewer is typing", () => {
  const input = document.createElement("input");
  const div = document.createElement("div");
  expect(isTyping(new KeyboardEvent("keydown"))).toBe(false);
  const typing = new KeyboardEvent("keydown");
  Object.defineProperty(typing, "target", { value: input });
  expect(isTyping(typing)).toBe(true);
  const notTyping = new KeyboardEvent("keydown");
  Object.defineProperty(notTyping, "target", { value: div });
  expect(isTyping(notTyping)).toBe(false);
});
