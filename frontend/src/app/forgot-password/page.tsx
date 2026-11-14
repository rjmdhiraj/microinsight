"use client";

import React, { useState } from "react";
import Link from "next/link";
import { AuthCard } from "@/components/auth/auth-card";
import { api, ApiError } from "@/lib/api-client";
import { Loader2, ArrowLeft } from "lucide-react";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isSubmitted, setIsSubmitted] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email || isPending) return;

    setIsPending(true);
    setError(null);

    try {
      await api.auth.forgotPassword({
        email: email.trim().toLowerCase(),
      });
      // Generic confirmation - never reveals whether user exists
      setIsSubmitted(true);
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 429) {
        setError("Too many password reset attempts. Please wait a few moments before trying again.");
      } else {
        // Even on internal errors, provide generic confirmation or safe error
        setIsSubmitted(true);
      }
    } finally {
      setIsPending(false);
    }
  };

  if (isSubmitted) {
    return (
      <AuthCard
        title="Check your inbox"
        subtitle="Password reset link dispatched"
        success="If an account exists with this email address, instructions to reset your password have been sent."
        footer={
          <Link
            href="/login"
            className="inline-flex items-center gap-1.5 font-medium text-accent hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded p-0.5"
          >
            <ArrowLeft className="w-3.5 h-3.5" /> Return to Login
          </Link>
        }
      >
        <div className="text-center py-4 text-xs text-text-secondary leading-relaxed">
          Please check your inbox and spam folder. Reset links expire after 1 hour for security.
        </div>
      </AuthCard>
    );
  }

  return (
    <AuthCard
      title="Reset your password"
      subtitle="Enter your email address and we'll send a password recovery link."
      error={error}
      footer={
        <Link
          href="/login"
          className="inline-flex items-center gap-1.5 font-medium text-accent hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded p-0.5"
        >
          <ArrowLeft className="w-3.5 h-3.5" /> Back to sign in
        </Link>
      }
    >
      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        <div>
          <label
            htmlFor="reset-email"
            className="block text-xs font-medium text-text mb-1"
          >
            Email address
          </label>
          <input
            id="reset-email"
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

        <button
          type="submit"
          disabled={!email.trim() || isPending}
          className="w-full mt-2 py-2.5 px-4 rounded-lg bg-accent text-white font-medium text-xs flex items-center justify-center gap-2 hover:bg-accent/90 transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer shadow-sm"
        >
          {isPending ? (
            <>
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              <span>Sending reset link...</span>
            </>
          ) : (
            <span>Send reset link</span>
          )}
        </button>
      </form>
    </AuthCard>
  );
}
