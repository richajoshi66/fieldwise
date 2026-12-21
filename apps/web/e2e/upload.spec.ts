import { expect, test } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { mockApi } from "./mock-api";

const PAGE = fileURLToPath(new URL("./fixtures/page.jpg", import.meta.url));

test("an uploaded page is read, then opens for review", async ({ page }) => {
  const api = await mockApi(page);
  await page.goto("/");
  await expect(page.locator("a.queue-row").first()).toBeVisible();

  await page.keyboard.press("u");
  const dialog = page.getByRole("dialog", { name: "Upload a page" });
  await expect(dialog).toBeVisible();
  await dialog.locator("input[type=file]").setInputFiles(PAGE);
  await expect(dialog.getByText("page.jpg")).toBeVisible();
  await dialog.getByRole("button", { name: "Upload and read" }).click();

  const upload = api.requests.find((r) => r.method === "POST" && r.path === "/v1/documents");
  expect(upload).toBeTruthy();
  await expect(page).toHaveURL(`/documents/${api.uploadId}`);
  await expect(page.getByRole("heading", { name: "Reading the page" })).toBeVisible();
  await expect(page.locator(".step-active")).toHaveCount(3);

  api.finishReading(api.uploadId);
  // The page polls while the document is being read, then shows the workbench.
  await expect(page.locator(".field-row.is-active")).toBeVisible({ timeout: 5000 });
});

test("a file that is not an image is refused before it is sent", async ({ page }) => {
  const api = await mockApi(page);
  await page.goto("/");
  await page.getByRole("button", { name: "Upload" }).click();
  const dialog = page.getByRole("dialog", { name: "Upload a page" });
  await dialog.locator("input[type=file]").setInputFiles({
    name: "invoice.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.7"),
  });
  await expect(dialog.getByRole("alert")).toHaveText(/PDFs are not supported/);
  await expect(dialog.getByRole("button", { name: "Upload and read" })).toBeDisabled();
  expect(api.requests.some((r) => r.method === "POST")).toBe(false);
});

test("a page that could not be read says why", async ({ page }) => {
  const api = await mockApi(page);
  await page.goto("/");
  await page.keyboard.press("u");
  const dialog = page.getByRole("dialog", { name: "Upload a page" });
  await dialog.locator("input[type=file]").setInputFiles(PAGE);
  await dialog.getByRole("button", { name: "Upload and read" }).click();
  await expect(page.getByRole("heading", { name: "Reading the page" })).toBeVisible();
  api.failReading(api.uploadId, "RateLimitedError");
  await expect(page.getByRole("heading", { name: "This page could not be read" })).toBeVisible();
  await expect(page.getByText(/quota ran out/)).toBeVisible();
});

test("the models page compares measured models and lists the runs still to record", async ({
  page,
}) => {
  await mockApi(page);
  await page.goto("/models");
  await expect(page.getByRole("heading", { name: "Models", level: 1 })).toBeVisible();
  await expect(page.locator(".interval-dot")).toHaveCount(3);
  await expect(page.locator(".interval-pending")).toHaveCount(3);
  const table = page.locator(".models-table");
  await expect(table.getByText("98.4%")).toBeVisible();
  await expect(table.getByRole("button", { name: "Copy the command" })).toHaveCount(3);
});

test("a deployment with an admin token asks for it once, then uploads", async ({ page }) => {
  const api = await mockApi(page);
  await page.route("**/v1/documents", async (route, request) => {
    if (request.method() !== "POST") return route.fallback();
    if (request.headers().authorization !== "Bearer let-me-in") {
      return route.fulfill({
        status: 401,
        contentType: "application/json",
        body: JSON.stringify({
          error: { code: "unauthorized", message: "This endpoint needs the admin token." },
        }),
      });
    }
    return route.fallback();
  });
  await page.goto("/");
  await page.keyboard.press("u");
  const dialog = page.getByRole("dialog", { name: "Upload a page" });
  await dialog.locator("input[type=file]").setInputFiles(PAGE);
  await dialog.getByRole("button", { name: "Upload and read" }).click();
  await expect(dialog.getByRole("alert")).toHaveText(/admin token/);
  await dialog.getByLabel("Admin token").fill("let-me-in");
  await dialog.getByRole("button", { name: "Upload and read" }).click();
  await expect(page).toHaveURL(`/documents/${api.uploadId}`);
});
