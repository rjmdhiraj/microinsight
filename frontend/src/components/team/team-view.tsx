"use client";

import React, { useState, useEffect, useCallback } from "react";
import {
  Users,
  UserPlus,
  Trash2,
  Mail,
  Shield,
  ShieldAlert,
  Check,
  AlertTriangle,
  RefreshCw,
  X,
  Clock,
} from "lucide-react";
import { UserMeResponse, OrgMemberItem, InviteItem } from "@/types/api";
import { api, ApiError } from "@/lib/api-client";

interface TeamViewProps {
  currentUser?: UserMeResponse | null;
}

export function TeamView({ currentUser: initialUser }: TeamViewProps) {
  const [currentUser, setCurrentUser] = useState<UserMeResponse | null>(initialUser || null);
  const [members, setMembers] = useState<OrgMemberItem[]>([]);
  const [invites, setInvites] = useState<InviteItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  // Invite modal state
  const [isInviteModalOpen, setIsInviteModalOpen] = useState(false);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<"Member" | "Owner">("Member");
  const [isSubmittingInvite, setIsSubmittingInvite] = useState(false);
  const [inviteModalError, setInviteModalError] = useState<string | null>(null);

  useEffect(() => {
    if (initialUser) {
      setCurrentUser(initialUser);
    } else {
      api.auth.getMe().then(setCurrentUser).catch(() => {});
    }
  }, [initialUser]);

  const isOwner = currentUser?.role?.toLowerCase() === "owner";

  const loadTeamData = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const [membersRes, invitesRes] = await Promise.all([
        api.orgs.listMembers(),
        api.orgs.listInvites().catch(() => ({ invites: [] })),
      ]);
      setMembers(membersRes.members || []);
      setInvites(invitesRes.invites || []);
    } catch (err: any) {
      setError(err.detail || err.message || "Failed to load team data.");
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    loadTeamData();
  }, [loadTeamData]);

  const handleSendInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!inviteEmail.trim() || isSubmittingInvite) return;

    setIsSubmittingInvite(true);
    setInviteModalError(null);
    try {
      await api.orgs.createInvite({
        email: inviteEmail.trim().toLowerCase(),
        role: inviteRole,
      });
      setSuccess(`Invitation successfully sent to ${inviteEmail.trim()}.`);
      setInviteEmail("");
      setIsInviteModalOpen(false);
      loadTeamData();
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 403) {
        setInviteModalError("Permission denied: Only organization owners can invite members.");
      } else {
        setInviteModalError(err.detail || "Failed to send invitation.");
      }
    } finally {
      setIsSubmittingInvite(false);
    }
  };

  const handleRevokeInvite = async (inviteId: string) => {
    setError(null);
    setSuccess(null);
    try {
      await api.orgs.revokeInvite(inviteId);
      setSuccess("Invitation revoked successfully.");
      loadTeamData();
    } catch (err: any) {
      setError(err.detail || "Failed to revoke invitation.");
    }
  };

  const handleRemoveMember = async (userId: string, email: string) => {
    if (!confirm(`Are you sure you want to remove ${email} from the organization?`)) {
      return;
    }
    setError(null);
    setSuccess(null);
    try {
      await api.orgs.removeMember(userId);
      setSuccess(`Member ${email} was removed from the organization.`);
      loadTeamData();
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 403) {
        setError("Permission denied: Only organization owners can remove members.");
      } else {
        setError(err.detail || "Failed to remove member.");
      }
    }
  };

  return (
    <div className="space-y-6 max-w-5xl mx-auto" role="region" aria-label="Team Members & Invitations">
      {/* Header Banner */}
      <div className="p-6 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-[var(--accent)]/10 text-[var(--accent)] flex items-center justify-center font-bold">
              <Users className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-lg font-semibold tracking-tight text-[var(--color-text-primary)]">
                Team & Access Management
              </h1>
              <p className="text-xs text-[var(--color-text-secondary)]">
                Manage organization members, pending invitations, and role-based permissions.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={loadTeamData}
              disabled={isLoading}
              className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] hover:bg-[var(--surface)] text-[var(--color-text-secondary)] transition-colors"
              aria-label="Refresh team members"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isLoading ? "animate-spin" : ""}`} />
              <span>Refresh</span>
            </button>

            {/* Owner-only Invite Button: strictly hidden for Members */}
            {isOwner && (
              <button
                onClick={() => {
                  setInviteModalError(null);
                  setIsInviteModalOpen(true);
                }}
                className="flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-semibold rounded-xl bg-[var(--color-text-primary)] text-[var(--background)] hover:opacity-90 transition-opacity"
                aria-label="Invite Member"
              >
                <UserPlus className="w-3.5 h-3.5" />
                <span>Invite Member</span>
              </button>
            )}
          </div>
        </div>

        {/* Informational notice for Members */}
        {!isOwner && (
          <div
            role="status"
            className="p-3.5 rounded-xl border border-amber-500/20 bg-amber-500/10 text-amber-950 dark:text-amber-100 font-medium text-xs flex items-start gap-2.5"
          >
            <ShieldAlert className="w-4 h-4 shrink-0 mt-0.5 text-amber-600 dark:text-amber-400" />
            <div>
              <strong>Member Permissions:</strong> You have Member access. Inviting or removing members requires Owner privileges.
            </div>
          </div>
        )}
      </div>

      {/* Global Alerts */}
      {error && (
        <div
          role="alert"
          aria-live="assertive"
          className="p-4 rounded-xl border border-rose-500/20 bg-rose-500/10 text-rose-600 dark:text-rose-400 text-xs flex items-center justify-between"
        >
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
          <button onClick={() => setError(null)} className="text-rose-600 hover:text-rose-700 font-semibold text-xs ml-4">
            Dismiss
          </button>
        </div>
      )}

      {success && (
        <div
          role="status"
          aria-live="polite"
          className="p-4 rounded-xl border border-emerald-500/20 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 text-xs flex items-center justify-between"
        >
          <div className="flex items-center gap-2">
            <Check className="w-4 h-4 shrink-0" />
            <span>{success}</span>
          </div>
          <button onClick={() => setSuccess(null)} className="text-emerald-600 hover:text-emerald-700 font-semibold text-xs ml-4">
            Dismiss
          </button>
        </div>
      )}

      {/* Active Members Table */}
      <div className="p-6 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-4">
        <div className="flex items-center justify-between">
          <div className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-tertiary)]">
            Active Members ({members.length})
          </div>
        </div>

        {isLoading ? (
          <div className="p-8 text-center text-xs text-[var(--color-text-secondary)]">
            Loading team members...
          </div>
        ) : members.length === 0 ? (
          <div className="p-8 text-center rounded-xl border border-dashed border-[var(--border)] text-xs text-[var(--color-text-secondary)]">
            No team members found.
          </div>
        ) : (
          <div className="divide-y divide-[var(--border)] rounded-xl border border-[var(--border)] overflow-hidden">
            {members.map((m) => {
              const isCurrentUser = m.user_id === currentUser?.id;
              const isMemberOwner = m.role.toLowerCase() === "owner";
              return (
                <div
                  key={m.user_id}
                  className="flex items-center justify-between p-4 bg-[var(--surface-raised)] hover:bg-[var(--surface)] text-xs transition-colors"
                >
                  <div className="flex items-center gap-3">
                    <div className="w-8 h-8 rounded-full bg-[var(--border)] flex items-center justify-center font-bold text-xs text-[var(--color-text-secondary)]">
                      {(m.full_name || m.email).charAt(0).toUpperCase()}
                    </div>
                    <div>
                      <div className="font-semibold text-[var(--color-text-primary)] flex items-center gap-2">
                        <span>{m.full_name || m.email.split("@")[0]}</span>
                        {isCurrentUser && (
                          <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[var(--surface)] border border-[var(--border)] text-[var(--color-text-tertiary)]">
                            You
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-[var(--color-text-secondary)] font-mono">
                        {m.email}
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-4">
                    <span
                      className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold ${
                        isMemberOwner
                          ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20"
                          : "bg-blue-500/10 text-blue-600 dark:text-blue-400 border border-blue-500/20"
                      }`}
                    >
                      {isMemberOwner ? <Shield className="w-3 h-3" /> : <ShieldAlert className="w-3 h-3" />}
                      <span>{m.role}</span>
                    </span>

                    <span className="text-[11px] text-[var(--color-text-tertiary)] hidden sm:inline">
                      Joined {new Date(m.joined_at).toLocaleDateString()}
                    </span>

                    {/* Remove Member button: ONLY rendered if caller is Owner, and cannot remove oneself */}
                    {isOwner && !isCurrentUser && (
                      <button
                        onClick={() => handleRemoveMember(m.user_id, m.email)}
                        className="p-1.5 text-rose-500 hover:bg-rose-500/10 rounded-lg transition-colors"
                        title={`Remove ${m.email}`}
                        aria-label={`Remove member ${m.email}`}
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Pending Invitations Table */}
      <div className="p-6 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-4">
        <div className="flex items-center justify-between">
          <div className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-tertiary)]">
            Pending Invitations ({invites.length})
          </div>
        </div>

        {invites.length === 0 ? (
          <div className="p-6 text-center rounded-xl border border-dashed border-[var(--border)] text-xs text-[var(--color-text-tertiary)]">
            No pending member invitations.
          </div>
        ) : (
          <div className="divide-y divide-[var(--border)] rounded-xl border border-[var(--border)] overflow-hidden">
            {invites.map((inv) => (
              <div
                key={inv.id}
                className="flex items-center justify-between p-3.5 bg-[var(--surface-raised)] hover:bg-[var(--surface)] text-xs transition-colors"
              >
                <div className="flex items-center gap-3">
                  <div className="w-7 h-7 rounded-full bg-amber-500/10 text-amber-500 flex items-center justify-center">
                    <Mail className="w-3.5 h-3.5" />
                  </div>
                  <div>
                    <div className="font-semibold text-[var(--color-text-primary)] font-mono">{inv.email}</div>
                    <div className="flex items-center gap-2 text-[11px] text-[var(--color-text-tertiary)]">
                      <Clock className="w-3 h-3" />
                      <span>Expires {new Date(inv.expires_at).toLocaleDateString()}</span>
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-3">
                  <span className="px-2 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wider border border-[var(--border)] bg-[var(--surface)] text-[var(--color-text-secondary)]">
                    {inv.role}
                  </span>

                  {isOwner && (
                    <button
                      onClick={() => handleRevokeInvite(inv.id)}
                      className="px-2.5 py-1 text-[11px] font-semibold text-rose-500 hover:bg-rose-500/10 rounded-lg transition-colors"
                      aria-label={`Revoke invitation for ${inv.email}`}
                    >
                      Revoke
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Invite Member Modal Dialog */}
      {isInviteModalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="invite-modal-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm p-4"
        >
          <div className="w-full max-w-md rounded-2xl border border-[var(--border)] bg-[var(--surface-raised)] p-6 shadow-2xl space-y-4">
            <div className="flex items-center justify-between">
              <h2 id="invite-modal-title" className="text-base font-semibold text-[var(--color-text-primary)] flex items-center gap-2">
                <UserPlus className="w-4 h-4 text-[var(--accent)]" />
                <span>Invite Team Member</span>
              </h2>
              <button
                onClick={() => setIsInviteModalOpen(false)}
                className="p-1 text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)] rounded-lg"
                aria-label="Close dialog"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <p className="text-xs text-[var(--color-text-secondary)]">
              Send an email invitation with a secure link to join your organization on MicroInsight.
            </p>

            {inviteModalError && (
              <div
                role="alert"
                className="p-3 rounded-xl border border-rose-500/20 bg-rose-500/10 text-rose-600 dark:text-rose-400 text-xs"
              >
                {inviteModalError}
              </div>
            )}

            <form onSubmit={handleSendInvite} className="space-y-4">
              <div className="space-y-1.5">
                <label htmlFor="invite-email" className="block text-xs font-semibold text-[var(--color-text-primary)]">
                  Email Address
                </label>
                <input
                  id="invite-email"
                  type="email"
                  required
                  placeholder="colleague@company.com"
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  className="w-full text-xs px-3.5 py-2.5 rounded-xl border border-[var(--border)] bg-[var(--surface)] text-[var(--color-text-primary)] placeholder-[var(--color-text-tertiary)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]"
                />
              </div>

              <div className="space-y-1.5">
                <label htmlFor="invite-role" className="block text-xs font-semibold text-[var(--color-text-primary)]">
                  Role
                </label>
                <select
                  id="invite-role"
                  value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value as "Member" | "Owner")}
                  className="w-full text-xs px-3.5 py-2.5 rounded-xl border border-[var(--border)] bg-[var(--surface)] text-[var(--color-text-primary)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]"
                >
                  <option value="Member">Member (View telemetry, acknowledge incidents)</option>
                  <option value="Owner">Owner (Full administrative and key management access)</option>
                </select>
              </div>

              <div className="flex items-center justify-end gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => setIsInviteModalOpen(false)}
                  className="px-4 py-2 text-xs font-semibold rounded-xl border border-[var(--border)] bg-[var(--surface)] hover:bg-[var(--surface-raised)] text-[var(--color-text-secondary)] transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={!inviteEmail.trim() || isSubmittingInvite}
                  className="flex items-center gap-1.5 px-4 py-2 text-xs font-semibold rounded-xl bg-[var(--color-text-primary)] text-[var(--background)] hover:opacity-90 disabled:opacity-50 transition-opacity"
                >
                  {isSubmittingInvite ? (
                    <>
                      <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                      <span>Sending...</span>
                    </>
                  ) : (
                    <>
                      <Mail className="w-3.5 h-3.5" />
                      <span>Send Invitation</span>
                    </>
                  )}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
