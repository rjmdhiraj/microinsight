"use client";

import React, { useEffect, useState, Suspense } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AuthCard } from "@/components/auth/auth-card";
import { PasswordChecklist } from "@/components/auth/password-checklist";
import { api, ApiError } from "@/lib/api-client";
import { evaluatePasswordRules, scrubParamFromUrlHistory } from "@/lib/auth-utils";
import { Loader2, ArrowRight } from "lucide-react";

function ResetPasswordForm() {
  const searchParams = useSearchParams();
  const [token, setToken] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isSuccess, setIsSuccess] = useState(false);

  useEffect(() => {
    const rawToken = searchParams.get("token");
    if (rawToken) {
      setToken(rawToken);
      // Immediately scrub sensitive token from browser history
      scrubParamFromUrlHistory("token");
    }
  }, [searchParams]);

  const { isValid: isPasswordValid } = evaluatePasswordRules(password);
  const passwordsMatch = password.length > 0 && password === confirmPassword;
  const isFormValid = token.trim().length > 0 && isPasswordValid && passwordsMatch;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!isFormValid || isPending) return;

    if (!passwordsMatch) {
      setError("Passwords do not match.");
      return;
    }

    setIsPending(true);
    setError(null);

    try {
      await api.auth.resetPassword({
        token: token.trim(),
        new_password: password,
      });
      setIsSuccess(true);
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 400) {
        setError("The password reset token is invalid or has expired. Please request a new link.");
      } else {
        setError(err.detail || "Failed to reset password. Please try again.");
      }
    } finally {
      setIsPending(false);
    }
  };

  if (isSuccess) {
    return (
      <AuthCard
        title="Password updated"
        subtitle="Security credentials refreshed"
        success="Your password has been reset successfully. All existing active sessions have been invalidated for security."
        footer={
          <Link
            href="/login"
            className="inline-flex items-center gap-1.5 font-medium text-accent hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded p-0.5"
          >
            Sign in with new password <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        }
      >
        <div className="text-center py-4 text-xs text-text-secondary leading-relaxed">
          Please sign in to continue accessing your MicroInsight workspace.
        </div>
      </AuthCard>
    );
  }

  return (
    <AuthCard
      title="Create new password"
      subtitle="Choose a strong, unique password for your account"
      error={error}
      footer={
        <span>
          Remember your password?{" "}
          <Link
            href="/login"
            className="font-medium text-accent hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded p-0.5"
          >
            Sign in
          </Link>
        </span>
      }
    >
      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        {/* Token Input if missing from URL */}
        <div>
          <label
            htmlFor="reset-token"
            className="block text-xs font-medium text-text mb-1"
          >
            Reset Token <span className="text-red-500">*</span>
          </label>
          <input
            id="reset-token"
            name="token"
            type="text"
            required
            autoFocus={!token}
            placeholder="Security token from email"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            disabled={isPending}
            className="w-full px-3 py-2 rounded-lg border border-border bg-surface text-text text-xs placeholder:text-text-tertiary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent transition-all disabled:opacity-50 font-mono"
          />
        </div>

        {/* New Password */}
        <div>
          <label
            htmlFor="new-password"
            className="block text-xs font-medium text-text mb-1"
          >
            New Password <span className="text-red-500">*</span>
          </label>
          <input
            id="new-password"
            name="password"
            type="password"
            required
            autoComplete="new-password"
            placeholder="••••••••••••"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            disabled={isPending}
            className="w-full px-3 py-2 rounded-lg border border-border bg-surface text-text text-xs placeholder:text-text-tertiary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent transition-all disabled:opacity-50"
          />
          <PasswordChecklist password={password} showAlways={password.length > 0} />
        </div>

        {/* Confirm Password */}
        <div>
          <label
            htmlFor="confirm-password"
            className="block text-xs font-medium text-text mb-1"
          >
            Confirm Password <span className="text-red-500">*</span>
          </label>
          <input
            id="confirm-password"
            name="confirmPassword"
            type="password"
            required
            autoComplete="new-password"
            placeholder="••••••••••••"
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            disabled={isPending}
            className="w-full px-3 py-2 rounded-lg border border-border bg-surface text-text text-xs placeholder:text-text-tertiary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent transition-all disabled:opacity-50"
          />
          {confirmPassword.length > 0 && !passwordsMatch && (
            <p className="mt-1 text-[11px] text-red-500 font-medium">
              Passwords do not match
            </p>
          )}
        </div>

        {/* Submit */}
        <button
          type="submit"
          disabled={!isFormValid || isPending}
          className="w-full mt-2 py-2.5 px-4 rounded-lg bg-accent text-white font-medium text-xs flex items-center justify-center gap-2 hover:bg-accent/90 transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer shadow-sm"
        >
          {isPending ? (
            <>
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              <span>Updating password...</span>
            </>
          ) : (
            <span>Update Password</span>
          )}
        </button>
      </form>
    </AuthCard>
  );
}

export default function ResetPasswordPage() {
  return (
    <Suspense
      fallback={
        <AuthCard title="Choose a new password" subtitle="Loading recovery session...">
          <div className="py-8 flex items-center justify-center">
            <Loader2 className="w-6 h-6 animate-spin text-accent" />
          </div>
        </AuthCard>
      }
    >
      <ResetPasswordForm />
    </Suspense>
  );
}
