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
  for (const path of ["/", `/documents/${FIRST.id}`, "/automation"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow, path).toBeLessThanOrEqual(0);
  }
});
