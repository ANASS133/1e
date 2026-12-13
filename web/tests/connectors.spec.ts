import { test, expect } from "@playwright/test";
test("engine selection, export fallback and opt-in separation", async ({
  page,
}) => {
  test.setTimeout(65000);
  await page.goto("/admin");
  await page.getByLabel("Password").fill("browser-fixture");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.getByRole("button", { name: "Data Sources" }).click();
  await page.getByRole("button", { name: "Integrations" }).click();
  await expect(page.locator(".connector")).toHaveCount(8);
  await page.getByRole("button", { name: /Crawlee JavaScript/ }).click();
  await expect(page.getByLabel("Directory engine")).toHaveValue("crawlee_js");
  await page.getByLabel("Data source").selectOption("file");
  await page.getByLabel("Upload file").setInputFiles({
    name: "directory.html",
    mimeType: "text/html",
    buffer: Buffer.from(
      '<a href="https://directory-child.example.org/">Example</a>',
    ),
  });
  await page
    .getByPlaceholder("Original HTTPS directory URL")
    .fill("https://directory.example.org/");
  await page
    .getByPlaceholder("Source, license or permission reference")
    .fill("Authorized test fixture");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Queue import" }).click();
  await expect(page.getByRole("status")).toContainText("Import queued");
  await page.getByLabel("Data source").selectOption("omkarcloud");
  await expect(
    page.getByRole("button", { name: "Queue API search" }),
  ).toBeDisabled();
  await page.getByRole("button", { name: "Use an existing export" }).click();
  await expect(page.getByLabel("Data source")).toHaveValue("omkarcloud_file");
  await page.getByRole("button", { name: "Mailpop review" }).click();
  await page
    .getByPlaceholder("Original HTTPS contact page")
    .fill("https://team.example.fr/contact");
  await page
    .locator("input[type=file]")
    .setInputFiles({
      name: "contact.html",
      mimeType: "text/html",
      buffer: Buffer.from(
        '<a href="mailto:contact@team.example.fr">Contact</a>',
      ),
    });
  await page
    .getByPlaceholder("Permission reference")
    .fill("Browser test fixture");
  await page.getByRole("checkbox").check();
  await page.getByRole("button", { name: "Review addresses" }).click();
  await expect(
    page.getByText("contact@team.example.fr", { exact: true }),
  ).toBeVisible({ timeout: 15000 });
  await page.getByRole("button", { name: "Review", exact: true }).click();
  await page
    .getByPlaceholder("Designated inquiry category")
    .fill("Fixture inquiry");
  await page.getByRole("checkbox", { name: /explicitly designated/ }).check();
  await page.getByRole("button", { name: "Save without subscription" }).click();
  await expect(page.getByRole("status")).toContainText("unsubscribed");
  await page.getByRole("button", { name: "Contact Database" }).click();
  await expect(page.getByRole("cell", { name: "unsubscribed" })).toBeVisible();
  await page.getByRole("button", { name: "Subscribers" }).click();
  await expect(
    page.getByText("contact@team.example.fr", { exact: true }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Discovered Websites" }).click();
  await expect(
    page.getByText("directory-child.example.org", { exact: true }),
  ).toBeVisible({ timeout: 16000 });
});
