// A small in-memory API built from recorded responses, with the same review
// rules as the server: versions, If-Match, 412 with the current field.
import { readFileSync } from "node:fs";
import type { Page, Request } from "@playwright/test";

const fixture = (name: string): unknown =>
  JSON.parse(readFileSync(new URL(`./fixtures/${name}`, import.meta.url), "utf8"));

interface Field {
  name: string;
  value: string | null;
  extracted_value: string | null;
  status: string;
  version: number;
  label: string;
}

interface Detail {
  id: string;
  status: string;
  fields: Field[];
}

interface Policy {
  target_accuracy: number;
  threshold: number;
  validation_curve: { threshold: number; accuracy: number }[];
}

export interface MockApi {
  documents: Record<string, Detail>;
  requests: { method: string; path: string; body: unknown; ifMatch: string | null }[];
  /** Change a field behind the reviewer's back, as a second reviewer would. */
  otherReviewer: (documentId: string, field: string, value: string) => void;
}

export const FIRST = fixture("document.json") as Detail;
export const SECOND = fixture("document-2.json") as Detail;

export async function mockApi(page: Page): Promise<MockApi> {
  const documents: Record<string, Detail> = {
    [FIRST.id]: structuredClone(FIRST),
    [SECOND.id]: structuredClone(SECOND),
  };
  const policies = fixture("policies.json") as Policy[];
  const api: MockApi = {
    documents,
    requests: [],
    otherReviewer(documentId, name, value) {
      const field = documents[documentId]?.fields.find((f) => f.name === name);
      if (!field) throw new Error(`no field ${name}`);
      Object.assign(field, { value, status: "corrected", version: field.version + 1 });
    },
  };
  const image = readFileSync(new URL("./fixtures/page.jpg", import.meta.url));

  const json = (body: unknown, status = 200, headers: Record<string, string> = {}) => ({
    status,
    contentType: "application/json",
    headers,
    body: JSON.stringify(body),
  });
  const error = (status: number, code: string, extra: object = {}) =>
    json(
      { error: { code, message: code.replaceAll("_", " "), correlation_id: "test", ...extra } },
      status,
    );

  await page.route("**/v1/**", async (route, request: Request) => {
    const url = new URL(request.url());
    const path = url.pathname;
    const method = request.method();
    const body: unknown = request.postData() ? JSON.parse(request.postData() ?? "null") : null;
    api.requests.push({ method, path, body, ifMatch: request.headers()["if-match"] ?? null });

    if (path === "/v1/documents") return route.fulfill(json(fixture("documents.json")));
    if (path === "/v1/policies") return route.fulfill(json(policies));
    if (path === "/v1/metrics/automation") return route.fulfill(json(fixture("metrics.json")));
    if (path.endsWith("/pages/1/image")) {
      return route.fulfill({ status: 200, contentType: "image/jpeg", body: image });
    }
    const put = /^\/v1\/policies\/(\w+)$/.exec(path);
    if (put && method === "PUT") {
      const target = (body as { target_accuracy: number }).target_accuracy;
      const policy = policies[0];
      if (!policy) return route.fulfill(error(404, "policy_not_found"));
      const reached = policy.validation_curve.filter((p) => p.accuracy >= target);
      if (!reached.length) return route.fulfill(error(422, "target_unreachable"));
      policy.target_accuracy = target;
      policy.threshold = Math.min(...reached.map((p) => p.threshold));
      return route.fulfill(json(policy));
    }
    const doc = /^\/v1\/documents\/([\w-]+)$/.exec(path);
    if (doc) {
      const detail = documents[doc[1] ?? ""];
      return detail ? route.fulfill(json(detail)) : route.fulfill(error(404, "document_not_found"));
    }
    const patch = /^\/v1\/documents\/([\w-]+)\/fields\/(\w+)$/.exec(path);
    if (patch && method === "PATCH") {
      const detail = documents[patch[1] ?? ""];
      const field = detail?.fields.find((f) => f.name === patch[2]);
      if (!detail || !field) return route.fulfill(error(404, "field_not_found"));
      const ifMatch = request.headers()["if-match"];
      if (!ifMatch) return route.fulfill(error(428, "version_required"));
      if (Number(ifMatch.replaceAll('"', "")) !== field.version) {
        return route.fulfill(error(412, "version_conflict", { current: field }));
      }
      const review = body as { action: string; value?: string | null };
      const after = review.action === "correct" ? (review.value ?? null) : field.value;
      Object.assign(field, {
        status: review.action === "correct" && after !== field.value ? "corrected" : "confirmed",
        value: after,
        version: field.version + 1,
      });
      detail.status = detail.fields.some((f) => f.status === "needs_review")
        ? "needs_review"
        : "completed";
      return route.fulfill(
        json({ field, document_status: detail.status }, 200, { ETag: `"${field.version}"` }),
      );
    }
    return route.fulfill(error(404, "not_found"));
  });
  return api;
}
