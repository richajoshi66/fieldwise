import { expect, test } from "@playwright/test";
import { FIRST, SECOND, mockApi } from "./mock-api";

const firstOpen = FIRST.fields.find((f) => f.status === "needs_review");
if (!firstOpen) throw new Error("fixture needs an open field");
const openCount = FIRST.fields.filter((f) => f.status === "needs_review").length;

test("the queue opens the least confident document from the keyboard", async ({ page }) => {
  await mockApi(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Review queue" })).toBeVisible();
  const rows = page.locator("a.queue-row");
  await expect(rows).toHaveCount(6);
  await rows.first().focus();
  await page.keyboard.press("j");
  await expect(rows.nth(1)).toBeFocused();
  await page.keyboard.press("k");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Receipt 011" })).toBeVisible();
});

test("a reviewer accepts a field with Enter and moves to the next doubtful one", async ({
  page,
}) => {
  const api = await mockApi(page);
  await page.goto(`/documents/${FIRST.id}`);
  const active = page.locator(".field-row.is-active");
  await expect(active.getByRole("heading")).toHaveText(firstOpen.label);
  await expect(page.locator(".field-box.is-active")).toBeVisible(); // found on the page

  await page.keyboard.press("Enter");
  await expect(
    page.getByText(`${openCount - 1} of ${FIRST.fields.length} fields need you`),
  ).toBeVisible();
  const patch = api.requests.find((r) => r.method === "PATCH");
  expect(patch?.ifMatch).toBe(`"${firstOpen.version}"`);
  expect(patch?.body).toMatchObject({ action: "confirm" });
  await expect(active.getByRole("heading")).not.toHaveText(firstOpen.label);
});

test("a correction is typed in place and saved with Enter", async ({ page }) => {
  const api = await mockApi(page);
  await page.goto(`/documents/${FIRST.id}`);
  await expect(page.locator(".field-row.is-active")).toBeVisible();
  await page.keyboard.press("e");
  const input = page.getByLabel(`Correct value for ${firstOpen.label}`);
  await expect(input).toBeFocused();
  await input.fill("999,000");
  await page.keyboard.press("Enter");
  await expect(page.locator(".field-row", { hasText: "999,000" })).toContainText("Corrected");
  expect(api.requests.find((r) => r.method === "PATCH")?.body).toMatchObject({
    action: "correct",
    value: "999,000",
  });
});

test("when another reviewer got there first, nothing is overwritten", async ({ page }) => {
  const api = await mockApi(page);
  await page.goto(`/documents/${FIRST.id}`);
  await expect(page.locator(".field-row.is-active")).toBeVisible();
  api.otherReviewer(FIRST.id, firstOpen.name, "111,000");

  await page.keyboard.press("Enter");
  const conflict = page.getByRole("alert").filter({ hasText: "Someone else got here first" });
  await expect(conflict).toContainText("111,000");
  expect(api.documents[FIRST.id]?.fields.find((f) => f.name === firstOpen.name)?.value).toBe(
    "111,000",
  );

  await conflict.getByRole("button", { name: "Keep theirs" }).click();
  await expect(conflict).toBeHidden();
  await expect(page.locator(".field-row", { hasText: firstOpen.label })).toContainText("111,000");
});

test("the next document is one key away", async ({ page }) => {
  await mockApi(page);
  await page.goto(`/documents/${FIRST.id}`);
  await expect(page.locator(".field-row.is-active")).toBeVisible();
  await page.keyboard.press("]");
  await expect(page).toHaveURL(new RegExp(SECOND.id));
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Receipt 000");
});

test("moving the target previews the split, and applying it saves the policy", async ({ page }) => {
  const api = await mockApi(page);
  await page.goto("/automation");
  const slider = page.getByRole("slider", { name: /Accuracy target/ });
  const automated = page.locator(".readout", { hasText: "Open fields automated" });
  const before = await automated.locator(".readout-value").innerText();

  await slider.focus();
  for (let i = 0; i < 25; i++) await page.keyboard.press("ArrowLeft");
  await expect(page.locator(".readout-target .readout-value")).toHaveText("95.5%");
  await expect(automated.locator(".readout-value")).not.toHaveText(before);
  await expect(automated).toContainText("against now");

  await page.getByRole("button", { name: "Apply 95.5% target" }).click();
  await expect(page.locator(".applied")).toHaveText(/^Applied 95\.5%/);
  expect(api.requests.find((r) => r.method === "PUT")?.body).toEqual({ target_accuracy: 0.955 });
});

test("the command palette finds a document by name", async ({ page }) => {
  await mockApi(page);
  await page.goto("/automation");
  await page.keyboard.press("Control+k");
  const input = page.getByRole("combobox", { name: "Command or document" });
  await expect(input).toBeFocused();
  await input.fill("receipt 000");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(new RegExp(SECOND.id));
});
