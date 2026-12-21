import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { ConfidenceGauge } from "./ConfidenceGauge";

it("reads out the confidence and the threshold", () => {
  render(<ConfidenceGauge confidence={0.72} threshold={0.9346} />);
  expect(screen.getByRole("meter")).toHaveAttribute(
    "aria-valuetext",
    "72.0% confidence, threshold 93.5%",
  );
});

it("marks a confidence below the threshold", () => {
  const { container } = render(<ConfidenceGauge confidence={0.5} threshold={0.9} />);
  expect(container.querySelector(".gauge-fill")).toHaveClass("is-below");
});
