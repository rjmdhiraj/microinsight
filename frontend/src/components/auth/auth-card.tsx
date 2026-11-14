"use client";

import React from "react";
import Link from "next/link";
import { useTheme } from "@/components/theme-provider";
import { Sun, Moon, ShieldCheck, AlertCircle, CheckCircle2 } from "lucide-react";

interface AuthCardProps {
  title: string;
  subtitle: string;
  error?: string | null;
  success?: string | null;
  children: React.ReactNode;
  footer?: React.ReactNode;
}

export function AuthCard({
  title,
  subtitle,
  error,
  success,
  children,
  footer,
}: AuthCardProps) {
  const { theme, toggleTheme } = useTheme();

  return (
    <div className="min-h-screen w-full flex flex-col items-center justify-center bg-bg p-4 sm:p-6 lg:p-8 font-sans antialiased text-text transition-colors">
      {/* Top right theme toggle */}
      <div className="absolute top-4 right-4 z-10">
        <button
          type="button"
          onClick={toggleTheme}
          aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
          className="p-2 rounded-lg border border-border bg-surface text-text-secondary hover:text-text hover:bg-surface-raised transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          {theme === "dark" ? (
            <Sun className="w-4 h-4 text-amber-400" />
          ) : (
            <Moon className="w-4 h-4 text-blue-500" />
          )}
        </button>
      </div>

      <div className="w-full max-w-[420px] flex flex-col items-center">
        {/* Logo / Brand Header */}
        <Link
          href="/"
          className="flex items-center gap-2 mb-6 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded-lg p-1"
        >
          <div className="w-9 h-9 rounded-lg bg-accent/10 border border-accent/20 flex items-center justify-center text-accent">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <span className="font-semibold text-lg tracking-tight text-text">
            Micro<span className="text-accent">Insight</span>
          </span>
        </Link>

        {/* Auth Card Container */}
        <div className="w-full rounded-2xl border border-border bg-surface-raised p-6 sm:p-8 shadow-sm">
          <div className="mb-6 text-center">
            <h1 className="text-xl font-semibold tracking-tight text-text mb-1.5">
              {title}
            </h1>
            <p className="text-xs text-text-secondary leading-relaxed">
              {subtitle}
            </p>
          </div>

          {/* Accessible Error Alert Banner */}
          {error && (
            <div
              role="alert"
              aria-live="polite"
              className="mb-5 flex items-start gap-2.5 p-3 rounded-lg border border-red-500/20 bg-red-500/10 text-red-600 dark:text-red-400 text-xs leading-relaxed"
            >
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <div className="flex-1 font-medium">{error}</div>
            </div>
          )}

          {/* Accessible Success Status Banner */}
          {success && (
            <div
              role="status"
              aria-live="polite"
              className="mb-5 flex items-start gap-2.5 p-3 rounded-lg border border-emerald-500/20 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 text-xs leading-relaxed"
            >
              <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
              <div className="flex-1 font-medium">{success}</div>
            </div>
          )}

          {/* Form Content */}
          {children}
        </div>

        {/* Footer Navigation */}
        {footer && (
          <div className="mt-6 text-center text-xs text-text-secondary">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}
