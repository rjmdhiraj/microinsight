"use client";

import React, { useEffect, useState, Suspense } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { AuthCard } from "@/components/auth/auth-card";
import { api, ApiError } from "@/lib/api-client";
import { UserMeResponse } from "@/types/api";
import { scrubParamFromUrlHistory } from "@/lib/auth-utils";
import { Loader2, UserCheck, LogIn, ArrowRight } from "lucide-react";

function AcceptInviteContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const [token, setToken] = useState("");
  const [currentUser, setCurrentUser] = useState<UserMeResponse | null>(null);
  const [isCheckingAuth, setIsCheckingAuth] = useState(true);
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isSuccess, setIsSuccess] = useState(false);

  useEffect(() => {
    const rawToken = searchParams.get("token");
    if (rawToken) {
      setToken(rawToken);
      scrubParamFromUrlHistory("token");
    }

    // Check if user is authenticated
    api.auth
      .getMe()
      .then((user) => {
        setCurrentUser(user);
      })
      .catch(() => {
        setCurrentUser(null);
      })
      .finally(() => {
        setIsCheckingAuth(false);
      });
  }, [searchParams]);

  const handleAccept = async () => {
    if (!token.trim() || isPending) return;

    setIsPending(true);
    setError(null);

    try {
      await api.auth.acceptInvite(token.trim());
      setIsSuccess(true);
      setTimeout(() => {
        router.push("/");
      }, 1500);
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 400) {
        setError(
          err.detail || "Unable to accept invitation. The invitation may be expired or already accepted."
        );
      } else {
        setError(err.detail || "Failed to accept invitation.");
      }
    } finally {
      setIsPending(false);
    }
  };

  if (isCheckingAuth) {
    return (
      <AuthCard title="Organization Invitation" subtitle="Checking invitation credentials...">
        <div className="py-8 flex flex-col items-center justify-center gap-3">
          <Loader2 className="w-6 h-6 animate-spin text-accent" />
          <p className="text-xs text-text-secondary">Verifying session...</p>
        </div>
      </AuthCard>
    );
  }

  if (isSuccess) {
    return (
      <AuthCard
        title="Welcome to the Team"
        subtitle="Invitation accepted successfully"
        success="You have joined the organization. Redirecting to your workspace..."
      >
        <div className="py-6 flex flex-col items-center justify-center gap-3 text-center">
          <UserCheck className="w-8 h-8 text-emerald-500" />
          <p className="text-xs text-text-secondary">
            Loading telemetry dashboard...
          </p>
        </div>
      </AuthCard>
    );
  }

  // User is not authenticated -> prompt to login first
  if (!currentUser) {
    const loginRedirect = token ? `/login?next=${encodeURIComponent(`/accept-invite?token=${token}`)}` : "/login";
    return (
      <AuthCard
        title="Team Invitation"
        subtitle="Sign in to accept this invitation"
        error={error}
        footer={
          <span>
            Don&apos;t have an account?{" "}
            <Link
              href="/signup"
              className="font-medium text-accent hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded p-0.5"
            >
              Sign up
            </Link>
          </span>
        }
      >
        <div className="py-4 space-y-4 text-center">
          <p className="text-xs text-text-secondary leading-relaxed">
            You received an invitation to join a MicroInsight workspace. Please sign in to verify your account and join the team.
          </p>
          <Link
            href={loginRedirect}
            className="w-full py-2.5 px-4 rounded-lg bg-accent text-white font-medium text-xs flex items-center justify-center gap-2 hover:bg-accent/90 transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent shadow-sm"
          >
            <LogIn className="w-3.5 h-3.5" />
            <span>Sign in to accept</span>
          </Link>
        </div>
      </AuthCard>
    );
  }

  // User is authenticated -> show invitation acceptance button
  return (
    <AuthCard
      title="Accept Team Invitation"
      subtitle="Join your team workspace in MicroInsight"
      error={error}
    >
      <div className="py-2 space-y-4">
        <div className="p-3 rounded-lg border border-border bg-surface text-xs text-text-secondary space-y-1">
          <span className="text-text-tertiary">Signed in as:</span>
          <div className="font-medium text-text">{currentUser.email}</div>
          <div className="text-[11px] text-text-tertiary">Current Org: {currentUser.org_name || currentUser.org_id}</div>
        </div>

        {!token ? (
          <div>
            <label
              htmlFor="invite-token-input"
              className="block text-xs font-medium text-text mb-1"
            >
              Invitation Token
            </label>
            <input
              id="invite-token-input"
              type="text"
              required
              placeholder="Paste invitation token"
              value={token}
              onChange={(e) => setToken(e.target.value)}
              disabled={isPending}
              className="w-full px-3 py-2 rounded-lg border border-border bg-surface text-text text-xs placeholder:text-text-tertiary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent transition-all font-mono"
            />
          </div>
        ) : null}

        <button
          type="button"
          onClick={handleAccept}
          disabled={!token.trim() || isPending}
          className="w-full py-2.5 px-4 rounded-lg bg-accent text-white font-medium text-xs flex items-center justify-center gap-2 hover:bg-accent/90 transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer shadow-sm"
        >
          {isPending ? (
            <>
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              <span>Joining team...</span>
            </>
          ) : (
            <>
              <span>Accept & Join Organization</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </>
          )}
        </button>
      </div>
    </AuthCard>
  );
}

export default function AcceptInvitePage() {
  return (
    <Suspense
      fallback={
        <AuthCard title="Team Invitation" subtitle="Loading invitation session...">
          <div className="py-8 flex items-center justify-center">
            <Loader2 className="w-6 h-6 animate-spin text-accent" />
          </div>
        </AuthCard>
      }
    >
      <AcceptInviteContent />
    </Suspense>
  );
}
