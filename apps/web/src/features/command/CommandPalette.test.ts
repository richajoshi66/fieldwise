import { expect, it } from "vitest";
import { matchesQuery } from "./CommandPalette";

it("matches palette commands on every word, in any order", () => {
  expect(matchesQuery("Open Receipt 042", "042 receipt")).toBe(true);
  expect(matchesQuery("Open Receipt 042", "invoice")).toBe(false);
  expect(matchesQuery("Go to the review queue", "")).toBe(true);
});
