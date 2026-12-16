import { expect, test, type Page } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.route("https://**/*", route => route.abort());
  await page.route("**/health", route => route.fulfill({ json: { status: "ok" } }));
  await page.route("**/api/**", route => route.fulfill({ status: 500, json: {} }));
});

async function lookup(page: Page) {
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Đăng nhập hệ thống" }).and(page.locator(":enabled")).or(page.getByText("Thử lại"))).toBeVisible();
  await page.getByPlaceholder(/Nhập MSSV:/).fill("TEST-NOT-FOUND");
  await page.getByRole("button", { name: "Tra cứu", exact: true }).click();
}

test("Mất kết nối không trả lịch mẫu", async ({ page }) => {
  await page.route("**/health", route => route.abort());
  await lookup(page);
  await expect(page.getByRole("alert")).toContainText("Chưa kết nối");
  await expect(page.getByText("Nguyễn Minh Anh")).toHaveCount(0);
});

test("Phân biệt HTTP 500 và kết quả rỗng", async ({ page }) => {
  await lookup(page);
  await expect(page.getByRole("alert")).toContainText("Không thể tải lịch học");
  await page.route("**/api/lookup/**", route => route.fulfill({ json: { student: null, sessions: [] } }));
  await lookup(page);
  await expect(page.getByText("Không tìm thấy lịch học cho MSSV này")).toBeVisible();
});

async function login(page: Page, username: string, role = "STUDENT") {
  const user = { id: 1, username, role, full_name: username, student_code: username };
  await page.route("**/api/auth/login", route => route.fulfill({ json: { user, access_token: username } }));
  await page.getByLabel("Tài khoản / Email / MSSV").fill(username);
  await page.getByLabel("Mật khẩu").fill("test");
  await page.getByRole("button", { name: "Đăng nhập hệ thống" }).click();
}

test("Không giữ thông báo khi đổi tài khoản", async ({ page }) => {
  await page.route("**/api/rooms", route => route.fulfill({ json: [] }));
  await page.route("**/api/lookup/**", route => route.fulfill({ json: { sessions: [] } }));
  await page.route("**/api/notifications", route => route.fulfill({
    json: route.request().headers().authorization === "Bearer SV1"
      ? [{ id: 1, category: "Tin", message: "Tin riêng SV1", tone: "b", is_unread: true }] : [],
  }));
  await page.goto("/");
  await login(page, "SV1");
  await expect(page.getByText("Tin riêng SV1")).toBeVisible();
  await page.getByLabel("Đăng xuất").first().click();
  await login(page, "SV2");
  await expect(page.getByText("Thông báo mới")).toBeVisible();
  await expect(page.getByText("Tin riêng SV1")).toHaveCount(0);
});

test("Quản trị báo lỗi và cho phép tải lại", async ({ page }) => {
  await page.goto("/");
  await login(page, "Staff", "ADMIN");
  await expect(page.getByRole("alert")).toContainText("Không thể tải dữ liệu quản trị");
  await expect(page.getByRole("button", { name: "Thử lại" })).toBeVisible();
});
