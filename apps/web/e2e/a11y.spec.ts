import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { FIRST, mockApi } from "./mock-api";

// Check the settled page: mid-animation, fading text would be measured half transparent.
test.use({ reducedMotion: "reduce" });

async function violations(page: Page) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  return results.violations.map((v) => `${v.id}: ${v.nodes.length} × ${v.help}`);
}

for (const scheme of ["light", "dark"] as const) {
  test.describe(`${scheme} mode`, () => {
    test.use({ colorScheme: scheme });

    test("the queue has no WCAG 2.2 AA violations", async ({ page }) => {
      await mockApi(page);
      await page.goto("/");
      await expect(page.locator("a.queue-row").first()).toBeVisible();
      expect(await violations(page)).toEqual([]);
    });

    test("the workbench has no WCAG 2.2 AA violations", async ({ page }) => {
      await mockApi(page);
      await page.goto(`/documents/${FIRST.id}`);
      await expect(page.locator(".field-row.is-active")).toBeVisible();
      await page.keyboard.press("r"); // answer key shown too
      expect(await violations(page)).toEqual([]);
    });

    test("the automation page has no WCAG 2.2 AA violations", async ({ page }) => {
      await mockApi(page);
      await page.goto("/automation");
      await expect(page.getByRole("slider")).toBeVisible();
      expect(await violations(page)).toEqual([]);
    });

    test("the models page has no WCAG 2.2 AA violations", async ({ page }) => {
      await mockApi(page);
      await page.goto("/models");
      await expect(page.locator(".interval-dot").first()).toBeVisible();
      expect(await violations(page)).toEqual([]);
    });

    test("the upload dialog has no WCAG 2.2 AA violations", async ({ page }) => {
      await mockApi(page);
      await page.goto("/");
      await page.keyboard.press("u");
      await expect(page.getByRole("dialog", { name: "Upload a page" })).toBeVisible();
      expect(await violations(page)).toEqual([]);
    });

    test("a page being read has no WCAG 2.2 AA violations", async ({ page }) => {
      const api = await mockApi(page);
      await page.goto("/");
      await page.keyboard.press("u");
      await page.locator("input[type=file]").setInputFiles({
        name: "page.png",
        mimeType: "image/png",
        buffer: Buffer.from("not really a png"),
      });
      await page.getByRole("button", { name: "Upload and read" }).click();
      await expect(page.getByRole("heading", { name: "Reading the page" })).toBeVisible();
      expect(await violations(page)).toEqual([]);
      api.failReading(api.uploadId, "ConfigurationError");
      await expect(
        page.getByRole("heading", { name: "This page could not be read" }),
      ).toBeVisible();
      expect(await violations(page)).toEqual([]);
    });

    test("the command palette has no WCAG 2.2 AA violations", async ({ page }) => {
      await mockApi(page);
      await page.goto("/");
      await page.keyboard.press("Control+k");
      await expect(page.getByRole("combobox")).toBeFocused();
      expect(await violations(page)).toEqual([]);
    });
  });
}

test("nothing scrolls sideways on a narrow screen", async ({ page }) => {
  await mockApi(page);
  for (const path of ["/", `/documents/${FIRST.id}`, "/automation", "/models"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow, path).toBeLessThanOrEqual(0);
  }
});
