import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, json, request } from "./client";
import {
  DocumentDetail,
  DocumentPage,
  Field,
  Metrics,
  Policy,
  ReviewResult,
  type DocumentDetail as Detail,
} from "./schemas";
import { z } from "zod";

export type QueueFilter = "needs_review" | "completed" | "all";

export const keys = {
  documents: (filter: QueueFilter) => ["documents", filter] as const,
  document: (id: string) => ["document", id] as const,
  policies: ["policies"] as const,
  metrics: ["metrics"] as const,
};

export function useDocuments(filter: QueueFilter) {
  const query = filter === "all" ? "" : `&status=${filter}`;
  return useQuery({
    queryKey: keys.documents(filter),
    queryFn: async () => (await request(`/v1/documents?limit=200${query}`, DocumentPage)).data,
  });
}

export function useDocument(id: string) {
  return useQuery({
    queryKey: keys.document(id),
    queryFn: async () => (await request(`/v1/documents/${id}`, DocumentDetail)).data,
  });
}

export function usePolicies() {
  return useQuery({
    queryKey: keys.policies,
    queryFn: async () => (await request("/v1/policies", z.array(Policy))).data,
  });
}

export function useMetrics() {
  return useQuery({
    queryKey: keys.metrics,
    queryFn: async () => (await request("/v1/metrics/automation", z.array(Metrics))).data,
  });
}

export interface ReviewInput {
  documentId: string;
  field: Field;
  action: "confirm" | "correct";
  value?: string | null;
  secondsSpent?: number;
}

/** A review that lost a race: the field as the other reviewer left it. */
export class ReviewConflict extends Error {
  constructor(
    readonly current: Field,
    readonly attempted: ReviewInput,
  ) {
    super(`${current.label} changed while you were looking at it.`);
    this.name = "ReviewConflict";
  }
}

function replaceField(detail: Detail, field: Field, status?: string): Detail {
  const fields = detail.fields.map((f) => (f.name === field.name ? field : f));
  const count = (s: Field["status"]) => fields.filter((f) => f.status === s).length;
  return {
    ...detail,
    fields,
    status: status ?? detail.status,
    auto_accepted: count("auto_accepted"),
    needs_review: count("needs_review"),
    confirmed: count("confirmed"),
    corrected: count("corrected"),
  };
}

export function useReview() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (input: ReviewInput) => {
      const body: Record<string, unknown> = { action: input.action };
      if (input.action === "correct") body.value = input.value ?? null;
      if (input.secondsSpent !== undefined) body.seconds_spent = input.secondsSpent;
      try {
        const { data } = await request(
          `/v1/documents/${input.documentId}/fields/${input.field.name}`,
          ReviewResult,
          json("PATCH", body, { "If-Match": `"${input.field.version}"` }),
        );
        return data;
      } catch (error) {
        if (error instanceof ApiError && error.status === 412) {
          throw new ReviewConflict(Field.parse(error.details.current), input);
        }
        throw error;
      }
    },
    onSuccess: (result, input) => {
      client.setQueryData<Detail>(keys.document(input.documentId), (detail) =>
        detail ? replaceField(detail, result.field, result.document_status) : detail,
      );
      void client.invalidateQueries({ queryKey: ["documents"] });
      void client.invalidateQueries({ queryKey: keys.metrics });
      void client.invalidateQueries({ queryKey: keys.policies });
    },
    onError: (error, input) => {
      if (error instanceof ReviewConflict) {
        client.setQueryData<Detail>(keys.document(input.documentId), (detail) =>
          detail ? replaceField(detail, error.current) : detail,
        );
        void client.invalidateQueries({ queryKey: keys.document(input.documentId) });
      }
    },
  });
}

export function useSetTarget() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ documentType, target }: { documentType: string; target: number }) =>
      (
        await request(
          `/v1/policies/${documentType}`,
          Policy,
          json("PUT", { target_accuracy: target }),
        )
      ).data,
    onSuccess: (policy) => {
      client.setQueryData<Policy[]>(keys.policies, (all) =>
        all?.map((p) => (p.document_type === policy.document_type ? policy : p)),
      );
      void client.invalidateQueries({ queryKey: ["documents"] });
      void client.invalidateQueries({ queryKey: ["document"] });
      void client.invalidateQueries({ queryKey: keys.metrics });
    },
  });
}
