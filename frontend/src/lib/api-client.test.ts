/**
 * Tests for api-client.ts:
 * 1. CSRF extraction and injection on mutating HTTP methods.
 * 2. Same-origin credentials handling.
 * 3. Error extraction.
 * 4. Zero sensitive data in localStorage / sessionStorage.
 */

import { describe, it, expect, beforeEach, vi, afterEach } from "vitest";
import { api, apiRequest, getCookie, getCsrfToken, ApiError } from "./api-client";

describe("MicroInsight API Client", () => {
  const originalFetch = global.fetch;

  let mockCookieStorage = "";
  const mockLocalStorage: Record<string, string> = {};
  const mockSessionStorage: Record<string, string> = {};

  beforeEach(() => {
    mockCookieStorage = "";
    for (const k of Object.keys(mockLocalStorage)) delete mockLocalStorage[k];
    for (const k of Object.keys(mockSessionStorage)) delete mockSessionStorage[k];

    (globalThis as any).document = {
      get cookie() {
        return mockCookieStorage;
      },
      set cookie(val: string) {
        mockCookieStorage = val;
      },
    };

    (globalThis as any).localStorage = {
      getItem: (k: string) => mockLocalStorage[k] ?? null,
      setItem: (k: string, v: string) => { mockLocalStorage[k] = v; },
      removeItem: (k: string) => { delete mockLocalStorage[k]; },
      clear: () => { for (const k of Object.keys(mockLocalStorage)) delete mockLocalStorage[k]; },
      get length() { return Object.keys(mockLocalStorage).length; }
    };

    (globalThis as any).sessionStorage = {
      getItem: (k: string) => mockSessionStorage[k] ?? null,
      setItem: (k: string, v: string) => { mockSessionStorage[k] = v; },
      removeItem: (k: string) => { delete mockSessionStorage[k]; },
      clear: () => { for (const k of Object.keys(mockSessionStorage)) delete mockSessionStorage[k]; },
      get length() { return Object.keys(mockSessionStorage).length; }
    };
  });

  afterEach(() => {
    global.fetch = originalFetch;
    vi.restoreAllMocks();
  });

  it("extracts csrf_token from document.cookie", () => {
    document.cookie = "other=123; csrf_token=test_csrf_token_abc; foo=bar";
    expect(getCookie("csrf_token")).toBe("test_csrf_token_abc");
    expect(getCsrfToken()).toBe("test_csrf_token_abc");
  });

  it("attaches x-csrf-token header on mutating requests (POST, PUT, DELETE)", async () => {
    document.cookie = "csrf_token=valid_csrf_token_12345";

    let capturedHeaders: Headers | undefined;
    let capturedCredentials: RequestCredentials | undefined;

    global.fetch = vi.fn().mockImplementation((url, init) => {
      capturedHeaders = new Headers(init?.headers);
      capturedCredentials = init?.credentials;
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve({ success: true }),
      });
    });

    const res = await apiRequest<{ success: boolean }>("/auth/logout", {
      method: "POST",
    });

    expect(res.success).toBe(true);
    expect(capturedHeaders?.get("x-csrf-token")).toBe("valid_csrf_token_12345");
    expect(capturedCredentials).toBe("same-origin");
  });

  it("does not attach x-csrf-token header on GET requests", async () => {
    document.cookie = "csrf_token=valid_csrf_token_12345";

    let capturedHeaders: Headers | undefined;

    global.fetch = vi.fn().mockImplementation((url, init) => {
      capturedHeaders = new Headers(init?.headers);
      return Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve({ id: "123" }),
      });
    });

    await apiRequest<{ id: string }>("/auth/me", {
      method: "GET",
    });

    expect(capturedHeaders?.has("x-csrf-token")).toBe(false);
  });

  it("throws structured ApiError on non-2xx responses", async () => {
    global.fetch = vi.fn().mockImplementation(() =>
      Promise.resolve({
        ok: false,
        status: 401,
        json: () => Promise.resolve({ detail: "Session token expired or missing" }),
      })
    );

    await expect(apiRequest("/auth/me")).rejects.toThrow(ApiError);
    try {
      await apiRequest("/auth/me");
    } catch (err: any) {
      expect(err.status).toBe(401);
      expect(err.detail).toBe("Session token expired or missing");
    }
  });

  it("guarantees zero tokens or secrets are stored in localStorage or sessionStorage", async () => {
    document.cookie = "csrf_token=secret_csrf; session_token=secret_session";

    global.fetch = vi.fn().mockImplementation(() =>
      Promise.resolve({
        ok: true,
        status: 200,
        json: () => Promise.resolve({ user_id: "u1", role: "Owner" }),
      })
    );

    await api.auth.login({ email: "user@example.com", password: "Password123!" });
    await api.auth.getMe();

    // Verify localStorage and sessionStorage remain completely empty
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
    expect(localStorage.getItem("token")).toBeNull();
    expect(localStorage.getItem("session")).toBeNull();
  });
});
