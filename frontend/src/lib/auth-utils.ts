/**
 * Authentication and Navigation Utilities:
 * - Safe Relative Path Redirect Sanitation (Anti-Open Redirect)
 * - Client-side Password Strength Rules Presentation
 * - Sensitive Token Redaction from Browser History
 */

/**
 * Validates and sanitizes redirect destinations against open-redirect attacks.
 * Allows ONLY safe relative paths starting with a single '/' and rejects:
 * - Protocol-relative URLs (//evil.com)
 * - Absolute URLs with schemes (http://, https://, javascript:)
 * - Backslash obfuscations (/\\evil.com, \evil.com)
 */
export function getSafeRedirectUrl(target: string | null | undefined, fallback: string = "/"): string {
  if (!target || typeof target !== "string") {
    return fallback;
  }

  const trimmed = target.trim();

  // Must begin with single '/' and not '//' or '/\'
  if (!trimmed.startsWith("/") || trimmed.startsWith("//") || trimmed.startsWith("/\\")) {
    return fallback;
  }

  // Must not contain any protocol scheme or control characters
  if (/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(trimmed)) {
    return fallback;
  }

  // Double check relative path using URL constructor with dummy base
  try {
    const dummyBase = "https://microinsight.local";
    const parsed = new URL(trimmed, dummyBase);
    if (parsed.origin !== dummyBase) {
      return fallback;
    }
    // Return relative pathname + search + hash only
    return parsed.pathname + parsed.search + parsed.hash;
  } catch {
    return fallback;
  }
}

export interface PasswordRule {
  id: string;
  label: string;
  passed: boolean;
}

export interface PasswordValidationResult {
  isValid: boolean;
  rules: PasswordRule[];
}

/**
 * Evaluates password against security guidelines.
 * Password rules are presented client-side for UX guidance,
 * and strictly verified server-side on submit.
 */
export function evaluatePasswordRules(password: string): PasswordValidationResult {
  const rules: PasswordRule[] = [
    {
      id: "length",
      label: "At least 8 characters",
      passed: password.length >= 8,
    },
    {
      id: "uppercase",
      label: "One uppercase letter (A-Z)",
      passed: /[A-Z]/.test(password),
    },
    {
      id: "lowercase",
      label: "One lowercase letter (a-z)",
      passed: /[a-z]/.test(password),
    },
    {
      id: "number",
      label: "One number (0-9)",
      passed: /[0-9]/.test(password),
    },
    {
      id: "special",
      label: "One special character (!@#$%^&*)",
      passed: /[!@#$%^&*()_+\-=\[\]{};':"\\|,.<>\/?]/.test(password),
    },
  ];

  const isValid = rules.every((r) => r.passed);
  return { isValid, rules };
}

/**
 * Removes sensitive parameters (e.g., token) from browser URL and history
 * via replaceState so tokens are never leaked via copy-paste or Referer headers.
 */
export function scrubParamFromUrlHistory(paramName: string): void {
  if (typeof window === "undefined" || !window.history || !window.location) {
    return;
  }
  try {
    const url = new URL(window.location.href);
    if (url.searchParams.has(paramName)) {
      url.searchParams.delete(paramName);
      const cleanUrl = url.pathname + (url.search ? url.search : "") + url.hash;
      window.history.replaceState({}, document.title, cleanUrl);
    }
  } catch {
    // Graceful no-op if URL parsing fails
  }
}
