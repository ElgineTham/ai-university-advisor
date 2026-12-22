import { afterEach, describe, expect, it, vi } from "vitest";
import { API_BASE } from "../src/api";
import { BASE } from "./fixtures";
import { openDetails, pick, screen, setNum, setupApp, ui, within } from "./helpers";

describe("AC-35 API_BASE env rule", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.resetModules();
  });

  it("AC-35 empty VITE_API_URL falls back to 127.0.0.1:8000", async () => {
    vi.stubEnv("VITE_API_URL", "");
    vi.resetModules();
    const mod = await import("../src/api");
    expect(mod.API_BASE).toBe("http://127.0.0.1:8000");
  });

  it("AC-35 VITE_API_URL value is used", async () => {
    vi.stubEnv("VITE_API_URL", "http://example.test:9000");
    vi.resetModules();
    const mod = await import("../src/api");
    expect(mod.API_BASE).toBe("http://example.test:9000");
  });
});

describe("AC-33 no other network use and no persistence", () => {
  it("AC-33 a full session only calls the four allowed endpoints and stores nothing", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    const { api, user } = await setupApp();
    await pick(user, "cse 121", "CSE 121");
    setNum(ui.total(), 30);
    await user.click(ui.advanced());
    await openDetails(user);
    await screen.findByRole("dialog", { name: "CSE 311 Foundations of Computing I" });
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Close" }));

    const allowed = new Set([
      `${BASE}/courses`,
      `${BASE}/starting-points`,
      `${BASE}/plan`,
      `${BASE}/courses/CSE%20311`,
    ]);
    expect(API_BASE).toBe(BASE);
    const urls = api.urls();
    expect(urls.length).toBeGreaterThanOrEqual(3);
    for (const u of urls) expect(allowed.has(u)).toBe(true);
    expect(urls.filter((u) => u === `${BASE}/courses`)).toHaveLength(1);
    expect(urls.filter((u) => u === `${BASE}/starting-points`)).toHaveLength(1);

    expect(setItem).not.toHaveBeenCalled();
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
    expect(document.cookie).toBe("");
  });

  it("AC-33 only GET /courses, GET /starting-points, POST /plan and GET /courses/<id> methods are used", async () => {
    const { api, user } = await setupApp();
    await openDetails(user);
    for (const [url, init] of api.fn.mock.calls as any[][]) {
      const method = String(init?.method ?? "GET").toUpperCase();
      if (String(url) === `${BASE}/plan`) expect(method).toBe("POST");
      else expect(method).toBe("GET");
    }
  });
});
