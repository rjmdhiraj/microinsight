"use client";

import React, { useState } from "react";
import Link from "next/link";
import { AuthCard } from "@/components/auth/auth-card";
import { PasswordChecklist } from "@/components/auth/password-checklist";
import { api, ApiError } from "@/lib/api-client";
import { evaluatePasswordRules } from "@/lib/auth-utils";
import { Loader2, ArrowRight } from "lucide-react";

export default function SignupPage() {
  const [orgName, setOrgName] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isSubmitted, setIsSubmitted] = useState(false);

  const { isValid: isPasswordValid } = evaluatePasswordRules(password);
  const isFormValid = orgName.trim().length >= 2 && email.includes("@") && isPasswordValid;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!isFormValid || isPending) return;

    setIsPending(true);
    setError(null);

    try {
      await api.auth.signup({
        full_name: name.trim() || undefined,
        email: email.trim().toLowerCase(),
        password,
      });
      // Zero sensitive data in localStorage!
      setIsSubmitted(true);
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 429) {
        setError("Too many registration requests. Please wait a few moments before trying again.");
      } else {
        setError(err.detail || "Unable to complete registration. Please check your inputs.");
      }
    } finally {
      setIsPending(false);
    }
  };

  if (isSubmitted) {
    return (
      <AuthCard
        title="Check your inbox"
        subtitle="Verification link dispatched"
        success="We have sent a verification email to your address. Please click the link in the message to activate your account."
        footer={
          <div className="space-y-2">
            <Link
              href="/login"
              className="inline-flex items-center gap-1.5 font-medium text-accent hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded p-0.5"
            >
              Continue to Login <ArrowRight className="w-3.5 h-3.5" />
            </Link>
          </div>
        }
      >
        <div className="text-center py-4 text-xs text-text-secondary leading-relaxed">
          Did not receive an email? Check your spam folder or contact your organization administrator.
        </div>
      </AuthCard>
    );
  }

  return (
    <AuthCard
      title="Create your account"
      subtitle="Observability and deterministic automated root cause analysis"
      error={error}
      footer={
        <span>
          Already have an account?{" "}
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
        {/* Organization Name */}
        <div>
          <label
            htmlFor="org-name"
            className="block text-xs font-medium text-text mb-1"
          >
            Organization Name <span className="text-red-500">*</span>
          </label>
          <input
            id="org-name"
            name="orgName"
            type="text"
            required
            autoFocus
            autoComplete="organization"
            placeholder="Acme Corp"
            value={orgName}
            onChange={(e) => setOrgName(e.target.value)}
            disabled={isPending}
            className="w-full px-3 py-2 rounded-lg border border-border bg-surface text-text text-xs placeholder:text-text-tertiary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent transition-all disabled:opacity-50"
          />
        </div>

        {/* Full Name */}
        <div>
          <label
            htmlFor="full-name"
            className="block text-xs font-medium text-text mb-1"
          >
            Full Name <span className="text-text-tertiary font-normal">(optional)</span>
          </label>
          <input
            id="full-name"
            name="name"
            type="text"
            autoComplete="name"
            placeholder="Jane Doe"
            value={name}
            onChange={(e) => setName(e.target.value)}
            disabled={isPending}
            className="w-full px-3 py-2 rounded-lg border border-border bg-surface text-text text-xs placeholder:text-text-tertiary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent transition-all disabled:opacity-50"
          />
        </div>

        {/* Email */}
        <div>
          <label
            htmlFor="work-email"
            className="block text-xs font-medium text-text mb-1"
          >
            Work Email <span className="text-red-500">*</span>
          </label>
          <input
            id="work-email"
            name="email"
            type="email"
            required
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
          <label
            htmlFor="signup-password"
            className="block text-xs font-medium text-text mb-1"
          >
            Password <span className="text-red-500">*</span>
          </label>
          <input
            id="signup-password"
            name="password"
            type="password"
            required
            autoComplete="new-password"
            placeholder="••••••••••••"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            disabled={isPending}
            aria-describedby="password-rules"
            className="w-full px-3 py-2 rounded-lg border border-border bg-surface text-text text-xs placeholder:text-text-tertiary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent transition-all disabled:opacity-50"
          />
          <div id="password-rules">
            <PasswordChecklist password={password} showAlways={password.length > 0} />
          </div>
        </div>

        {/* Submit Button */}
        <button
          type="submit"
          disabled={!isFormValid || isPending}
          className="w-full mt-2 py-2.5 px-4 rounded-lg bg-accent text-white font-medium text-xs flex items-center justify-center gap-2 hover:bg-accent/90 transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer shadow-sm"
        >
          {isPending ? (
            <>
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              <span>Creating workspace...</span>
            </>
          ) : (
            <span>Create workspace</span>
          )}
        </button>
      </form>
    </AuthCard>
  );
}
