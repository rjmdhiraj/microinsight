"use client";

import React from "react";
import { Check, Dot } from "lucide-react";
import { evaluatePasswordRules } from "@/lib/auth-utils";

interface PasswordChecklistProps {
  password: string;
  showAlways?: boolean;
}

export function PasswordChecklist({ password, showAlways = false }: PasswordChecklistProps) {
  if (!password && !showAlways) {
    return null;
  }

  const { rules } = evaluatePasswordRules(password);

  return (
    <div
      className="mt-2.5 p-3 rounded-lg border border-border bg-surface text-xs text-text-secondary space-y-1.5 transition-all"
      aria-label="Password requirements"
    >
      <div className="text-[11px] font-medium text-text uppercase tracking-wider mb-1">
        Password Requirements:
      </div>
      {rules.map((rule) => (
        <div
          key={rule.id}
          className={`flex items-center gap-1.5 transition-colors ${
            rule.passed ? "text-emerald-600 dark:text-emerald-400 font-medium" : "text-text-tertiary"
          }`}
        >
          {rule.passed ? (
            <Check className="w-3.5 h-3.5 shrink-0 stroke-[2.5]" />
          ) : (
            <Dot className="w-3.5 h-3.5 shrink-0" />
          )}
          <span>{rule.label}</span>
        </div>
      ))}
    </div>
  );
}
