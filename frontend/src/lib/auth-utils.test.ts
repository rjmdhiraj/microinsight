import { describe, it, expect } from "vitest";
import {
  getSafeRedirectUrl,
  evaluatePasswordRules,
  scrubParamFromUrlHistory,
} from "./auth-utils";

describe("Auth Utilities: Open-Redirect Prevention", () => {
  it("allows safe relative paths", () => {
    expect(getSafeRedirectUrl("/incidents")).toBe("/incidents");
    expect(getSafeRedirectUrl("/incidents/inc-123")).toBe("/incidents/inc-123");
    expect(getSafeRedirectUrl("/services?env=prod")).toBe("/services?env=prod");
    expect(getSafeRedirectUrl("/settings#team")).toBe("/settings#team");
  });

  it("rejects absolute URLs and protocol-relative attempts", () => {
    expect(getSafeRedirectUrl("https://evil.com")).toBe("/");
    expect(getSafeRedirectUrl("http://evil.com/phish")).toBe("/");
    expect(getSafeRedirectUrl("//evil.com")).toBe("/");
    expect(getSafeRedirectUrl("//evil.com/login")).toBe("/");
    expect(getSafeRedirectUrl("/\\evil.com")).toBe("/");
    expect(getSafeRedirectUrl("javascript:alert(1)")).toBe("/");
    expect(getSafeRedirectUrl("data:text/html,<h1>evil</h1>")).toBe("/");
  });

  it("handles null, empty, and whitespace strings safely", () => {
    expect(getSafeRedirectUrl(null)).toBe("/");
    expect(getSafeRedirectUrl(undefined)).toBe("/");
    expect(getSafeRedirectUrl("")).toBe("/");
    expect(getSafeRedirectUrl("   ")).toBe("/");
    expect(getSafeRedirectUrl("relative-without-slash")).toBe("/");
  });

  it("supports custom fallback URLs", () => {
    expect(getSafeRedirectUrl("https://evil.com", "/dashboard")).toBe("/dashboard");
    expect(getSafeRedirectUrl(null, "/login")).toBe("/login");
  });
});

describe("Auth Utilities: Password Rule Evaluation", () => {
  it("validates compliant password", () => {
    const res = evaluatePasswordRules("SecurePass123!");
    expect(res.isValid).toBe(true);
    expect(res.rules.every((r) => r.passed)).toBe(true);
  });

  it("flags missing uppercase", () => {
    const res = evaluatePasswordRules("securepass123!");
    expect(res.isValid).toBe(false);
    expect(res.rules.find((r) => r.id === "uppercase")?.passed).toBe(false);
  });

  it("flags too short password", () => {
    const res = evaluatePasswordRules("Pass1!");
    expect(res.isValid).toBe(false);
    expect(res.rules.find((r) => r.id === "length")?.passed).toBe(false);
  });

  it("flags missing special character", () => {
    const res = evaluatePasswordRules("SecurePass123");
    expect(res.isValid).toBe(false);
    expect(res.rules.find((r) => r.id === "special")?.passed).toBe(false);
  });
});

describe("Auth Utilities: Token Scrubbing", () => {
  it("removes token query parameter from window history without reloading", () => {
    const fakeHistory: any[] = [];
    (globalThis as any).window = {
      location: {
        href: "https://app.microinsight.io/reset-password?token=secret_reset_token_xyz&foo=bar",
      },
      history: {
        replaceState: (_data: any, _title: string, url: string) => {
          fakeHistory.push(url);
        },
      },
    };
    (globalThis as any).document = { title: "Reset Password" };

    scrubParamFromUrlHistory("token");
    expect(fakeHistory.length).toBe(1);
    expect(fakeHistory[0]).toBe("/reset-password?foo=bar");
    expect(fakeHistory[0]).not.toContain("secret_reset_token_xyz");
  });
});
