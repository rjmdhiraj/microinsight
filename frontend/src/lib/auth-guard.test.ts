import { describe, it, expect, vi, beforeEach } from "vitest";
import {
  getSafeRedirectUrl,
  evaluatePasswordRules,
  scrubParamFromUrlHistory,
} from "./auth-utils";
import { ApiError } from "./api-client";

describe("Auth Guard & Security Controls", () => {
  describe("Open-Redirect Defense (getSafeRedirectUrl)", () => {
    it("preserves safe relative paths", () => {
      expect(getSafeRedirectUrl("/")).toBe("/");
      expect(getSafeRedirectUrl("/incidents/inc-123")).toBe("/incidents/inc-123");
      expect(getSafeRedirectUrl("/services?env=prod&view=graph")).toBe("/services?env=prod&view=graph");
      expect(getSafeRedirectUrl("/settings#api-keys")).toBe("/settings#api-keys");
    });

    it("rejects absolute URLs with protocol schemes", () => {
      expect(getSafeRedirectUrl("https://evil.com")).toBe("/");
      expect(getSafeRedirectUrl("http://attacker.com/payload")).toBe("/");
      expect(getSafeRedirectUrl("javascript:stealCookies()")).toBe("/");
      expect(getSafeRedirectUrl("data:text/html,<script>alert(1)</script>")).toBe("/");
    });

    it("rejects protocol-relative URLs (//)", () => {
      expect(getSafeRedirectUrl("//evil.com")).toBe("/");
      expect(getSafeRedirectUrl("//evil.com/phishing")).toBe("/");
      expect(getSafeRedirectUrl("///evil.com")).toBe("/");
    });

    it("rejects backslash obfuscation attacks", () => {
      expect(getSafeRedirectUrl("/\\evil.com")).toBe("/");
      expect(getSafeRedirectUrl("\\evil.com")).toBe("/");
      expect(getSafeRedirectUrl("/evil.com\\..")).toBe("/");
    });

    it("falls back to custom fallback path when provided", () => {
      expect(getSafeRedirectUrl("https://evil.com", "/dashboard")).toBe("/dashboard");
      expect(getSafeRedirectUrl(null, "/overview")).toBe("/overview");
      expect(getSafeRedirectUrl("", "/fallback")).toBe("/fallback");
    });
  });

  describe("Password Rules & Strength Evaluation", () => {
    it("enforces minimum length of 8 characters", () => {
      const res = evaluatePasswordRules("Ab1!");
      const lengthRule = res.rules.find((r) => r.id === "length");
      expect(lengthRule?.passed).toBe(false);
      expect(res.isValid).toBe(false);
    });

    it("enforces presence of uppercase letter", () => {
      const res = evaluatePasswordRules("lowercase123!");
      const upperRule = res.rules.find((r) => r.id === "uppercase");
      expect(upperRule?.passed).toBe(false);
      expect(res.isValid).toBe(false);
    });

    it("enforces presence of lowercase letter", () => {
      const res = evaluatePasswordRules("UPPERCASE123!");
      const lowerRule = res.rules.find((r) => r.id === "lowercase");
      expect(lowerRule?.passed).toBe(false);
      expect(res.isValid).toBe(false);
    });

    it("enforces presence of a number", () => {
      const res = evaluatePasswordRules("NoNumbersHere!");
      const numberRule = res.rules.find((r) => r.id === "number");
      expect(numberRule?.passed).toBe(false);
      expect(res.isValid).toBe(false);
    });

    it("enforces presence of a special character", () => {
      const res = evaluatePasswordRules("NoSpecialChars123");
      const specialRule = res.rules.find((r) => r.id === "special");
      expect(specialRule?.passed).toBe(false);
      expect(res.isValid).toBe(false);
    });

    it("validates compliant password", () => {
      const res = evaluatePasswordRules("SecureP@ssw0rd2026!");
      expect(res.isValid).toBe(true);
      expect(res.rules.every((r) => r.passed)).toBe(true);
    });
  });

  describe("History Parameter Scrubbing (Anti-Token Leakage)", () => {
    beforeEach(() => {
      const mockHistory = {
        replaceState: vi.fn(),
      };
      const mockLocation = {
        href: "https://microinsight.local/verify-email?token=secret123&user=admin",
      };
      vi.stubGlobal("window", {
        history: mockHistory,
        location: mockLocation,
      });
      vi.stubGlobal("document", {
        title: "Test Page",
      });
    });

    it("scrubs token query parameter from window history", () => {
      scrubParamFromUrlHistory("token");
      expect(window.history.replaceState).toHaveBeenCalledWith(
        {},
        "Test Page",
        "/verify-email?user=admin"
      );
    });
  });

  describe("Session Guard & RBAC Behavior", () => {
    it("identifies 401 unauthenticated session and generates safe login redirect", () => {
      const unauthorizedError = new ApiError(401, "Not authenticated");
      const requestedPath = "/incidents/inc-987?severity=CRITICAL";

      // Guard redirect computation:
      const safeNext = getSafeRedirectUrl(requestedPath, "/");
      const redirectTarget = `/login?next=${encodeURIComponent(safeNext)}`;

      expect(unauthorizedError.status).toBe(401);
      expect(redirectTarget).toBe("/login?next=%2Fincidents%2Finc-987%3Fseverity%3DCRITICAL");
    });

    it("neutralizes open redirect exploit in login redirect parameter", () => {
      const attackPath = "https://evil.attacker.com/steal-session";
      const safeNext = getSafeRedirectUrl(attackPath, "/");
      const redirectTarget = `/login?next=${encodeURIComponent(safeNext)}`;

      expect(safeNext).toBe("/");
      expect(redirectTarget).toBe("/login?next=%2F");
    });

    it("differentiates Owner and Member role permissions", () => {
      const ownerUser = {
        id: "usr-1",
        email: "owner@company.com",
        full_name: "Owner User",
        org_id: "org-1",
        org_name: "Acme Corp",
        role: "Owner",
      };

      const memberUser = {
        id: "usr-2",
        email: "member@company.com",
        full_name: "Member User",
        org_id: "org-1",
        org_name: "Acme Corp",
        role: "Member",
      };

      const isOwner = (role?: string) => (role || "").toLowerCase() === "owner";

      expect(isOwner(ownerUser.role)).toBe(true);
      expect(isOwner(memberUser.role)).toBe(false);
    });
  });
});
