import { describe, expect, it } from "vitest";
import { failureReason, stage, untilNext, type JobLike } from "./processing";

const job = (overrides: Partial<JobLike> = {}): JobLike => ({
  status: "queued",
  attempts: 0,
  max_attempts: 5,
  next_attempt_at: null,
  last_error: null,
  ...overrides,
});

describe("stage", () => {
  it("waits for a worker before the first attempt", () => {
    expect(stage("received", job())).toBe("waiting");
    expect(stage("received", null)).toBe("waiting");
  });

  it("is reading while a worker holds the job", () => {
    expect(stage("processing", job({ status: "running", attempts: 1 }))).toBe("reading");
    expect(stage("received", job({ status: "running", attempts: 1 }))).toBe("reading");
  });

  it("is retrying after a failed attempt", () => {
    expect(stage("received", job({ attempts: 2, last_error: "RateLimitedError" }))).toBe(
      "retrying",
    );
  });

  it("is failed once the document has failed", () => {
    expect(stage("failed", job({ status: "failed", attempts: 5 }))).toBe("failed");
  });
});

describe("failureReason", () => {
  it("explains the kinds the worker records", () => {
    expect(failureReason("RateLimitedError")).toMatch(/quota/);
    expect(failureReason("ConfigurationError")).toMatch(/no model key/);
  });

  it("falls back to a general sentence", () => {
    expect(failureReason("KeyError")).toMatch(/Something went wrong/);
    expect(failureReason(null)).toMatch(/Something went wrong/);
  });
});

describe("untilNext", () => {
  const now = Date.parse("2026-12-21T10:00:00Z");

  it("counts seconds, then minutes", () => {
    expect(untilNext("2026-12-21T10:00:40Z", now)).toBe("in 40 s");
    expect(untilNext("2026-12-21T10:05:00Z", now)).toBe("in 5 min");
  });

  it("says now when the time has come, and nothing when there is no time", () => {
    expect(untilNext("2026-12-21T09:59:00Z", now)).toBe("now");
    expect(untilNext(null, now)).toBeNull();
  });
});
