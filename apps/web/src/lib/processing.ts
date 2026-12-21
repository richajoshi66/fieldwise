// What to tell someone looking at a document the worker has not finished with.

export interface JobLike {
  status: "queued" | "running" | "succeeded" | "failed";
  attempts: number;
  max_attempts: number;
  next_attempt_at: string | null;
  last_error: string | null;
}

export type Stage = "waiting" | "reading" | "retrying" | "failed";

export function stage(status: string, job: JobLike | null | undefined): Stage {
  if (status === "failed") return "failed";
  if (status === "processing" || job?.status === "running") return "reading";
  if (job && job.attempts > 0) return "retrying";
  return "waiting";
}

const REASONS: Record<string, string> = {
  RateLimitedError: "The model’s quota ran out for now.",
  ModelUnavailableError: "The model service was unavailable.",
  InvalidResponseError: "The model’s answer did not match the expected fields.",
  ConfigurationError: "The API has no model key configured, so nothing can be read.",
  PermanentError: "The page image or the confidence model is missing.",
};

/** A sentence for the kind of the last failure; the API never sends its message. */
export function failureReason(kind: string | null | undefined): string {
  if (!kind) return "Something went wrong while reading the page.";
  return REASONS[kind] ?? "Something went wrong while reading the page.";
}

/** "in 2 min", "in 40 s" or "now", from an ISO time. */
export function untilNext(iso: string | null, now: number): string | null {
  if (!iso) return null;
  const seconds = Math.round((Date.parse(iso) - now) / 1000);
  if (seconds <= 0) return "now";
  if (seconds < 90) return `in ${seconds} s`;
  return `in ${Math.round(seconds / 60)} min`;
}
