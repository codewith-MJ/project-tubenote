import { test, expect } from "@playwright/test";

test("로그인 상태 → 홈 진입 → 프로필 드롭다운으로 로그아웃 → /login 복귀", async ({
  page,
}) => {
  await page.goto("/");

  await expect(
    page.getByRole("heading", { name: /영상으로 공부하는 가장 빠른 방법/ }),
  ).toBeVisible();

  await page.getByRole("button", { name: "프로필 메뉴" }).click();
  await expect(page.getByText(process.env.E2E_TEST_USER_EMAIL!)).toBeVisible();
  await page.getByText("로그아웃").click();

  await expect(
    page.getByRole("button", { name: "Google로 로그인" }),
  ).toBeVisible();
});
