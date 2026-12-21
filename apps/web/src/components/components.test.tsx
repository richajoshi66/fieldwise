import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { StatusBar } from "./StatusBar";
import { StatusPill } from "./StatusPill";

it("labels every status with words, not only colour", () => {
  render(<StatusPill status="needs_review" />);
  expect(screen.getByText("Needs review")).toBeInTheDocument();
});

it("describes a document's split in its label", () => {
  render(
    <StatusBar
      document={{
        id: "1",
        reference: "Receipt 1",
        document_type: "receipt",
        status: "needs_review",
        source: "test",
        created_at: "2026-12-20T00:00:00Z",
        fields_total: 8,
        auto_accepted: 5,
        needs_review: 2,
        confirmed: 1,
        corrected: 0,
        lowest_confidence: 0.2,
      }}
    />,
  );
  expect(
    screen.getByRole("img", { name: "5 fields automated, 2 waiting for review, 1 reviewed" }),
  ).toBeInTheDocument();
});
