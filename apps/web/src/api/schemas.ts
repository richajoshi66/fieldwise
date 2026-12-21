// The API's response shapes. Every response is parsed, so a contract change
// fails loudly at the boundary instead of rendering wrong data.
import { z } from "zod";

export const FieldStatus = z.enum(["auto_accepted", "needs_review", "confirmed", "corrected"]);
export type FieldStatus = z.infer<typeof FieldStatus>;

export const Signals = z.object({
  present: z.boolean(),
  agrees: z.boolean(),
  grounded: z.boolean(),
  validator: z.enum(["pass", "fail", "none"]),
  page_readable: z.boolean(),
});
export type Signals = z.infer<typeof Signals>;

export const Field = z.object({
  name: z.string(),
  label: z.string(),
  kind: z.string(),
  value: z.string().nullable(),
  extracted_value: z.string().nullable(),
  confidence: z.number(),
  status: FieldStatus,
  version: z.number().int(),
  signals: Signals,
  provenance: z
    .object({
      box: z.tuple([z.number(), z.number(), z.number(), z.number()]),
      ocr_score: z.number(),
      occurrences: z.number().int(),
    })
    .nullable(),
  answer_key: z.array(z.string()).nullable(),
  matches_answer_key: z.boolean().nullable(),
});
export type Field = z.infer<typeof Field>;

export const DocumentSummary = z.object({
  id: z.string(),
  reference: z.string(),
  document_type: z.string(),
  status: z.string(),
  source: z.string(),
  created_at: z.string(),
  fields_total: z.number().int(),
  auto_accepted: z.number().int(),
  needs_review: z.number().int(),
  confirmed: z.number().int(),
  corrected: z.number().int(),
  lowest_confidence: z.number(),
});
export type DocumentSummary = z.infer<typeof DocumentSummary>;

export const DocumentPage = z.object({ items: z.array(DocumentSummary), total: z.number().int() });
export type DocumentPage = z.infer<typeof DocumentPage>;

export const Check = z.object({
  name: z.string(),
  fields: z.array(z.string()),
  status: z.enum(["pass", "fail", "skip"]),
});
export type Check = z.infer<typeof Check>;

export const Job = z.object({
  status: z.enum(["queued", "running", "succeeded", "failed"]),
  attempts: z.number().int(),
  max_attempts: z.number().int(),
  next_attempt_at: z.string().nullable(),
  last_error: z.string().nullable(),
});
export type Job = z.infer<typeof Job>;

export const DocumentDetail = DocumentSummary.extend({
  model: z.string(),
  confidence_model: z.string(),
  threshold: z.number().nullable(),
  target_accuracy: z.number().nullable(),
  page: z.object({
    number: z.number().int(),
    width: z.number().int(),
    height: z.number().int(),
    image_url: z.string(),
  }),
  fields: z.array(Field),
  items: z.array(z.record(z.string(), z.unknown())),
  checks: z.array(Check),
  // Documents seeded from evaluation runs were never processed by a job.
  job: Job.nullable().optional(),
});
export type DocumentDetail = z.infer<typeof DocumentDetail>;

export const ReviewResult = z.object({ field: Field, document_status: z.string() });
export type ReviewResult = z.infer<typeof ReviewResult>;

export const CurvePoint = z.object({
  threshold: z.number(),
  coverage: z.number(),
  accuracy: z.number(),
});
export type CurvePoint = z.infer<typeof CurvePoint>;

export const Policy = z.object({
  document_type: z.string(),
  confidence_model: z.string(),
  target_accuracy: z.number(),
  threshold: z.number(),
  highest_reachable_target: z.number(),
  validation_curve: z.array(CurvePoint),
  test_curve: z.array(CurvePoint),
  on_test: CurvePoint,
  open_field_confidences: z.array(z.number()),
});
export type Policy = z.infer<typeof Policy>;

export const Metrics = z.object({
  document_type: z.string(),
  documents: z.number().int(),
  documents_completed: z.number().int(),
  straight_through: z.number().int(),
  straight_through_rate: z.number(),
  fields: z.object({
    auto_accepted: z.number().int(),
    needs_review: z.number().int(),
    confirmed: z.number().int(),
    corrected: z.number().int(),
  }),
  reviews: z.number().int(),
  median_review_seconds: z.number().nullable(),
  answer_key: z.object({
    auto_accepted_checked: z.number().int(),
    auto_accepted_right: z.number().int(),
    auto_accepted_accuracy: z.number().nullable(),
  }),
});
export type Metrics = z.infer<typeof Metrics>;

export const UploadResult = z.object({
  id: z.string(),
  status: z.string(),
  duplicate: z.boolean(),
  url: z.string(),
});
export type UploadResult = z.infer<typeof UploadResult>;

export const DocumentType = z.object({
  name: z.string(),
  label: z.string(),
  prompt_version: z.string(),
  confidence_model: z.string(),
  available: z.boolean(),
  fields: z.array(z.object({ name: z.string(), label: z.string(), kind: z.string() })),
});
export type DocumentType = z.infer<typeof DocumentType>;

const maybe = z.number().nullable();

export const LeaderboardRow = z.object({
  model: z.string(),
  provider_model: z.string(),
  status: z.enum(["measured", "not_run"]),
  documents: z.number().int().nullable(),
  field_accuracy: maybe,
  field_accuracy_low: maybe,
  field_accuracy_high: maybe,
  fields_scored: z.number().int().nullable(),
  documents_all_right: maybe,
  invented_values: z.number().int().nullable(),
  failed_documents: z.number().int().nullable(),
  latency_ms_p50: maybe,
  latency_ms_p95: maybe,
  mean_input_tokens: maybe,
  mean_output_tokens: maybe,
  mean_thinking_tokens: maybe,
  cost_per_1000_documents: maybe,
  pipeline_cost_per_1000_documents: maybe,
  date: z.string().nullable(),
  commit: z.string().nullable(),
  run_command: z.string().nullable(),
});
export type LeaderboardRow = z.infer<typeof LeaderboardRow>;

export const Leaderboard = z.object({
  note: z.string(),
  prices: z.record(
    z.string(),
    z.object({
      input: z.number(),
      output: z.number(),
      source: z.string(),
      as_of: z.string(),
      note: z.string().nullable(),
    }),
  ),
  datasets: z.array(
    z.object({
      key: z.string(),
      label: z.string(),
      document_type: z.string(),
      rows: z.array(LeaderboardRow),
    }),
  ),
});
export type Leaderboard = z.infer<typeof Leaderboard>;

export const ErrorEnvelope = z.object({
  error: z.looseObject({
    code: z.string(),
    message: z.string(),
    correlation_id: z.string().optional(),
  }),
});
