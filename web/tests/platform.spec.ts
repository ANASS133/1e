import { test, expect } from "@playwright/test";
test("real counters, contribution controls and privacy", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("€0", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Give €1" }).first().click();
  await expect(page.getByRole("spinbutton")).toHaveValue("1");
  await expect(
    page.getByRole("button", { name: "Make a contribution" }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "€5", exact: true }).click();
  await expect(page.getByRole("spinbutton")).toHaveValue("5");
  await page
    .getByRole("checkbox", { name: "Contribute anonymously" })
    .uncheck();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Other amount" }).click();
  await page.getByRole("spinbutton").fill("7.25");
  await page.getByRole("button", { name: "Close" }).click();
  await page.getByRole("button", { name: "Privacy policy" }).click();
  await expect(page.getByRole("dialog")).toContainText(
    "We never enroll donors automatically",
  );
});
test("small screens and translated content", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/");
  for (const language of ["Français", "Deutsch", "العربية", "English"]) {
    await page.locator("button.lang").click();
    await page.getByRole("button", { name: language }).click();
    await expect(page.locator("html")).toHaveAttribute(
      "dir",
      language === "العربية" ? "rtl" : "ltr",
    );
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(375);
  }
  await page.getByLabel("Menu").click();
  await page.getByRole("link", { name: "FAQ" }).click();
  await page.locator("summary").first().click();
  await expect(page.locator("details[open]")).toContainText("family");
});
test("subscription requires explicit consent", async ({ page }) => {
  await page.goto("/");
  await page.getByPlaceholder("Your email address").fill("browser@example.org");
  await page.getByRole("button", { name: "Subscribe" }).click();
  await expect(page.getByRole("status")).toHaveCount(0);
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Subscribe" }).click();
  await expect(page.getByRole("status")).toContainText("Local preview");
});
test("admin authentication, discovery, template, updates, logout", async ({
  page,
}) => {
  await page.goto("/admin");
  await page.getByLabel("Password").fill("browser-fixture");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await page.getByLabel("Switch theme").click();
  await expect(page.locator(".admin")).toHaveClass(/dark/);
  await page.getByRole("button", { name: "Data Sources" }).click();
  await page.getByLabel("Upload file").setInputFiles({
    name: "fixture.csv",
    mimeType: "text/csv",
    buffer: Buffer.from("url,country\nexample.org,DE"),
  });
  await page
    .getByPlaceholder("Source, license or permission reference")
    .fill("Browser test fixture");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Queue import" }).click();
  await expect(page.getByRole("status")).toContainText("Import queued");
  await page.getByRole("button", { name: "Discovered Websites" }).click();
  await expect(page.getByText("example.org", { exact: true })).toBeVisible({
    timeout: 16000,
  });
  await page.getByRole("button", { name: "Email Templates" }).click();
  await page.getByPlaceholder("Subject").fill("Browser fixture");
  await page.getByPlaceholder("Plain text").fill("Keep this test private");
  await page.getByRole("button", { name: "Save template" }).click();
  await expect(
    page.getByRole("cell", { name: "Browser fixture" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Project Updates" }).click();
  await page.getByPlaceholder("Title").fill("Browser update");
  await page.getByPlaceholder("Plain text").fill("Browser test only");
  await page.getByRole("button", { name: "Publish" }).click();
  await expect(
    page.getByRole("cell", { name: "Browser update" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByLabel("Password")).toBeVisible();
  await page.goto("/");
  await expect(page.getByText("Browser update")).toBeVisible();
});
