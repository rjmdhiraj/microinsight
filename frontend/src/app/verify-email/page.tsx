"use client";

import React, { useEffect, useState, Suspense } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AuthCard } from "@/components/auth/auth-card";
import { api, ApiError } from "@/lib/api-client";
import { scrubParamFromUrlHistory } from "@/lib/auth-utils";
import { Loader2, CheckCircle2, ArrowRight } from "lucide-react";

function VerifyEmailContent() {
  const searchParams = useSearchParams();
  const [token, setToken] = useState<string>("");
  const [isPending, setIsPending] = useState(false);
  const [isSuccess, setIsSuccess] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const verifyToken = async (tok: string) => {
    if (!tok.trim()) return;
    setIsPending(true);
    setError(null);

    try {
      await api.auth.verifyEmail({ token: tok.trim() });
      setIsSuccess(true);
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 400) {
        setError("The verification link is invalid, expired, or has already been used.");
      } else {
        setError(err.detail || "Unable to verify email address. Please request a new verification link.");
      }
    } finally {
      setIsPending(false);
    }
  };

  useEffect(() => {
    const rawToken = searchParams.get("token");
    if (rawToken) {
      setToken(rawToken);
      // Immediately scrub sensitive token from browser address bar / history
      scrubParamFromUrlHistory("token");
      verifyToken(rawToken);
    }
  }, [searchParams]);

  const handleManualSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (token.trim()) {
      verifyToken(token.trim());
    }
  };

  if (isSuccess) {
    return (
      <AuthCard
        title="Email Verified"
        subtitle="Your identity has been confirmed"
        success="Your email address has been verified successfully. Your workspace is active and ready."
        footer={
          <Link
            href="/login"
            className="inline-flex items-center gap-1.5 font-medium text-accent hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded p-0.5"
          >
            Continue to Login <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        }
      >
        <div className="text-center py-4 text-xs text-text-secondary leading-relaxed">
          You can now sign in using your verified email address and password.
        </div>
      </AuthCard>
    );
  }

  return (
    <AuthCard
      title="Verify your email"
      subtitle="Confirming your address to activate your account"
      error={error}
      footer={
        <span>
          Return to{" "}
          <Link
            href="/login"
            className="font-medium text-accent hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded p-0.5"
          >
            Sign in
          </Link>
        </span>
      }
    >
      {isPending ? (
        <div className="py-8 flex flex-col items-center justify-center gap-3 text-center">
          <Loader2 className="w-6 h-6 animate-spin text-accent" />
          <p className="text-xs text-text-secondary">
            Verifying your security token...
          </p>
        </div>
      ) : (
        /* Empty / Manual Token Entry State */
        <form onSubmit={handleManualSubmit} className="space-y-4" noValidate>
          <div>
            <label
              htmlFor="verify-token"
              className="block text-xs font-medium text-text mb-1"
            >
              Verification Token
            </label>
            <input
              id="verify-token"
              name="token"
              type="text"
              required
              autoFocus
              placeholder="Paste token from verification email"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              disabled={isPending}
              className="w-full px-3 py-2 rounded-lg border border-border bg-surface text-text text-xs placeholder:text-text-tertiary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent transition-all disabled:opacity-50 font-mono"
            />
          </div>

          <button
            type="submit"
            disabled={!token.trim() || isPending}
            className="w-full py-2.5 px-4 rounded-lg bg-accent text-white font-medium text-xs flex items-center justify-center gap-2 hover:bg-accent/90 transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer shadow-sm"
          >
            <span>Verify Token</span>
          </button>
        </form>
      )}
    </AuthCard>
  );
}

export default function VerifyEmailPage() {
  return (
    <Suspense
      fallback={
        <AuthCard title="Verify your email" subtitle="Loading verification session...">
          <div className="py-8 flex items-center justify-center">
            <Loader2 className="w-6 h-6 animate-spin text-accent" />
          </div>
        </AuthCard>
      }
    >
      <VerifyEmailContent />
    </Suspense>
  );
}
