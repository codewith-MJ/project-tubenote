import { test, expect } from "@playwright/test";

test("로그인 상태 → ProfileCard 표시 → 로그아웃 → 비로그인 복귀", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByRole("heading", { name: "프로필" })).toBeVisible();
  await expect(page.getByText(process.env.E2E_TEST_USER_EMAIL!)).toBeVisible();

  await page.getByRole("button", { name: "로그아웃" }).click();

  await expect(
    page.getByRole("button", { name: "Google로 로그인" })
  ).toBeVisible();
});
