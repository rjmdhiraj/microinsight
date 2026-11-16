"use client";

import React, { useState, Suspense } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AuthCard } from "@/components/auth/auth-card";
import { api, ApiError } from "@/lib/api-client";
import { getSafeRedirectUrl } from "@/lib/auth-utils";
import { Loader2 } from "lucide-react";

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const nextParam = searchParams.get("next");

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email || !password || isPending) return;

    setIsPending(true);
    setError(null);

    try {
      await api.auth.login({
        email: email.trim().toLowerCase(),
        password,
      });

      // Browser automatically receives httpOnly session_token cookie.
      // Zero tokens or sensitive data written to localStorage!

      // Sanitize redirect target to prevent open-redirect vulnerabilities
      const targetUrl = getSafeRedirectUrl(nextParam, "/");
      router.push(targetUrl);
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 429) {
        setError("Account temporarily locked out due to too many failed attempts. Please wait 15 minutes before trying again.");
      } else {
        // Generic error message to prevent user enumeration
        setError("Invalid email or password.");
      }
    } finally {
      setIsPending(false);
    }
  };

  return (
    <AuthCard
      title="Sign in to MicroInsight"
      subtitle="Enter your credentials to access your telemetry and diagnostics"
      error={error}
      footer={
        <span>
          Don&apos;t have an account?{" "}
          <Link
            href="/signup"
            className="font-medium text-accent hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded p-0.5"
          >
            Create workspace
          </Link>
        </span>
      }
    >
      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        {/* Email */}
        <div>
          <label
            htmlFor="login-email"
            className="block text-xs font-medium text-text mb-1"
          >
            Email address
          </label>
          <input
            id="login-email"
            name="email"
            type="email"
            required
            autoFocus
            autoComplete="email"
            placeholder="name@company.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            disabled={isPending}
            className="w-full px-3 py-2 rounded-lg border border-border bg-surface text-text text-xs placeholder:text-text-tertiary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent transition-all disabled:opacity-50"
          />
        </div>

        {/* Password */}
        <div>
          <div className="flex items-center justify-between mb-1">
            <label
              htmlFor="login-password"
              className="block text-xs font-medium text-text"
            >
              Password
            </label>
          </div>
          <input
            id="login-password"
            name="password"
            type="password"
            required
            autoComplete="current-password"
            placeholder="••••••••••••"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            disabled={isPending}
            className="w-full px-3 py-2 rounded-lg border border-border bg-surface text-text text-xs placeholder:text-text-tertiary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent transition-all disabled:opacity-50"
          />
          <div className="flex justify-end mt-1.5">
            <Link
              href="/forgot-password"
              className="text-[11px] text-accent hover:underline focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-accent rounded"
            >
              Forgot password?
            </Link>
          </div>
        </div>

        {/* Submit */}
        <button
          type="submit"
          disabled={!email.trim() || !password || isPending}
          className="w-full mt-2 py-2.5 px-4 rounded-lg bg-accent text-white font-medium text-xs flex items-center justify-center gap-2 hover:bg-accent/90 transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer shadow-sm"
        >
          {isPending ? (
            <>
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              <span>Signing in...</span>
            </>
          ) : (
            <span>Sign in</span>
          )}
        </button>
      </form>
    </AuthCard>
  );
}

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <AuthCard title="Sign in to MicroInsight" subtitle="Loading authentication session...">
          <div className="py-8 flex items-center justify-center">
            <Loader2 className="w-6 h-6 animate-spin text-accent" />
          </div>
        </AuthCard>
      }
    >
      <LoginForm />
    </Suspense>
  );
}
