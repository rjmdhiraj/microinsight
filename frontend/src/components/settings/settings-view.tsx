"use client";

import React, { useState, useEffect, useCallback } from "react";
import {
  Key,
  Shield,
  ShieldAlert,
  Plus,
  Trash2,
  Copy,
  Check,
  AlertTriangle,
  Building,
  RefreshCw,
  Save,
} from "lucide-react";
import { UserMeResponse, ApiKeyItem } from "@/types/api";
import { api, ApiError } from "@/lib/api-client";

interface SettingsViewProps {
  currentUser?: UserMeResponse | null;
}

export function SettingsView({ currentUser: initialUser }: SettingsViewProps) {
  const [currentUser, setCurrentUser] = useState<UserMeResponse | null>(initialUser || null);
  const [apiKeys, setApiKeys] = useState<ApiKeyItem[]>([]);
  const [isLoadingKeys, setIsLoadingKeys] = useState(false);
  const [newKeyName, setNewKeyName] = useState("");
  const [isCreatingKey, setIsCreatingKey] = useState(false);
  const [createdKey, setCreatedKey] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);

  // Org settings
  const [orgName, setOrgName] = useState("");
  const [orgSlug, setOrgSlug] = useState("");
  const [isSavingOrg, setIsSavingOrg] = useState(false);

  useEffect(() => {
    if (initialUser) {
      setCurrentUser(initialUser);
      setOrgName(initialUser.org_name || "");
    } else {
      api.auth.getMe().then((u) => {
        setCurrentUser(u);
        setOrgName(u.org_name || "");
      }).catch(() => {});
    }

    api.orgs.getCurrent().then((org) => {
      setOrgName(org.name);
      setOrgSlug(org.slug);
    }).catch(() => {});
  }, [initialUser]);

  const isOwner = currentUser?.role?.toLowerCase() === "owner";

  const fetchKeys = useCallback(async () => {
    setIsLoadingKeys(true);
    setActionError(null);
    try {
      const res = await api.apikeys.list();
      setApiKeys(res.api_keys || []);
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 403) {
        setActionError("Permission denied: Owner role required to manage API keys.");
      } else {
        setActionError(err.detail || "Failed to load API keys.");
      }
    } finally {
      setIsLoadingKeys(false);
    }
  }, []);

  useEffect(() => {
    fetchKeys();
  }, [fetchKeys]);

  const handleUpdateOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!isOwner || isSavingOrg) return;

    setIsSavingOrg(true);
    setActionError(null);
    setActionSuccess(null);
    try {
      const res = await api.orgs.updateCurrent({
        name: orgName.trim(),
        slug: orgSlug.trim(),
      });
      setOrgName(res.name);
      setOrgSlug(res.slug);
      setActionSuccess("Organization settings updated successfully.");
    } catch (err: any) {
      setActionError(err.detail || "Failed to update organization details.");
    } finally {
      setIsSavingOrg(false);
    }
  };

  const handleCreateKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newKeyName.trim() || isCreatingKey) return;

    setIsCreatingKey(true);
    setActionError(null);
    setActionSuccess(null);
    setCreatedKey(null);

    try {
      const res = await api.apikeys.create(newKeyName.trim());
      setCreatedKey(res.api_key);
      setNewKeyName("");
      setActionSuccess(`API Key "${res.name}" generated successfully.`);
      fetchKeys();
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 403) {
        setActionError("Permission denied: Only organization owners can generate API keys.");
      } else {
        setActionError(err.detail || "Failed to generate API key.");
      }
    } finally {
      setIsCreatingKey(false);
    }
  };

  const handleRevokeKey = async (keyId: string) => {
    if (!confirm("Are you sure you want to revoke this API key? Services using it will be rejected immediately.")) {
      return;
    }
    setActionError(null);
    setActionSuccess(null);
    try {
      await api.apikeys.revoke(keyId);
      setActionSuccess("API key revoked successfully.");
      fetchKeys();
    } catch (err: any) {
      if (err instanceof ApiError && err.status === 403) {
        setActionError("Permission denied: Only organization owners can revoke API keys.");
      } else {
        setActionError(err.detail || "Failed to revoke API key.");
      }
    }
  };

  const handleCopyKey = () => {
    if (!createdKey) return;
    navigator.clipboard.writeText(createdKey);
    setCopiedKey(true);
    setTimeout(() => setCopiedKey(false), 2000);
  };

  return (
    <div className="space-y-6 max-w-5xl mx-auto" role="region" aria-label="Workspace Settings">
      {/* Header Banner */}
      <div className="p-6 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-[var(--accent)]/10 text-[var(--accent)] flex items-center justify-center font-bold">
              <Building className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-lg font-semibold tracking-tight text-[var(--color-text-primary)]">
                {currentUser?.org_name || orgName || "MicroInsight Workspace"}
              </h1>
              <p className="text-xs text-[var(--color-text-secondary)]">
                Manage organization details, RBAC policies, and telemetry ingestion keys.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <span
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold ${
                isOwner
                  ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20"
                  : "bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/20"
              }`}
            >
              {isOwner ? <Shield className="w-3.5 h-3.5" /> : <ShieldAlert className="w-3.5 h-3.5" />}
              <span>Role: {currentUser?.role || "Member"}</span>
            </span>
          </div>
        </div>

        {/* Informational notice for Members */}
        {!isOwner && (
          <div
            role="status"
            className="p-3.5 rounded-xl border border-amber-500/20 bg-amber-500/10 text-amber-950 dark:text-amber-100 font-medium text-xs flex items-start gap-2.5"
          >
            <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-600 dark:text-amber-400" />
            <div>
              <strong className="font-semibold">Member Permissions Notice:</strong> You are signed in as a Member. Organization settings and ingestion API key generation require Owner privileges.
            </div>
          </div>
        )}
      </div>

      {/* Action Notification Banners */}
      {actionError && (
        <div
          role="alert"
          aria-live="assertive"
          className="p-4 rounded-xl border border-rose-500/20 bg-rose-500/10 text-rose-600 dark:text-rose-400 text-xs flex items-center justify-between"
        >
          <div className="flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{actionError}</span>
          </div>
          <button
            onClick={() => setActionError(null)}
            className="text-rose-600 hover:text-rose-700 font-semibold text-xs ml-4"
          >
            Dismiss
          </button>
        </div>
      )}

      {actionSuccess && (
        <div
          role="status"
          aria-live="polite"
          className="p-4 rounded-xl border border-emerald-500/20 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 text-xs flex items-center justify-between"
        >
          <div className="flex items-center gap-2">
            <Check className="w-4 h-4 shrink-0" />
            <span>{actionSuccess}</span>
          </div>
          <button
            onClick={() => setActionSuccess(null)}
            className="text-emerald-600 hover:text-emerald-700 font-semibold text-xs ml-4"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Organization Details Section */}
      <div className="p-6 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-4">
        <div>
          <h2 className="text-sm font-semibold text-[var(--color-text-primary)] flex items-center gap-2">
            <Building className="w-4 h-4 text-[var(--accent)]" />
            <span>Workspace Profile</span>
          </h2>
          <p className="mt-1 text-xs text-[var(--color-text-secondary)]">
            Organization display name and URL identifier slug.
          </p>
        </div>

        <form onSubmit={handleUpdateOrg} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <label htmlFor="orgNameInput" className="block text-xs font-semibold text-[var(--color-text-primary)]">
                Organization Name
              </label>
              <input
                id="orgNameInput"
                type="text"
                disabled={!isOwner}
                value={orgName}
                onChange={(e) => setOrgName(e.target.value)}
                className="w-full text-xs px-3.5 py-2.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] text-[var(--color-text-primary)] disabled:opacity-60 focus:outline-none focus:ring-2 focus:ring-[var(--accent)]"
              />
            </div>
            <div className="space-y-1.5">
              <label htmlFor="orgSlugInput" className="block text-xs font-semibold text-[var(--color-text-primary)]">
                Organization Slug
              </label>
              <input
                id="orgSlugInput"
                type="text"
                disabled={!isOwner}
                value={orgSlug}
                onChange={(e) => setOrgSlug(e.target.value)}
                className="w-full text-xs px-3.5 py-2.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] text-[var(--color-text-primary)] disabled:opacity-60 focus:outline-none focus:ring-2 focus:ring-[var(--accent)]"
              />
            </div>
          </div>

          {isOwner && (
            <div className="flex justify-end pt-2">
              <button
                type="submit"
                disabled={isSavingOrg}
                className="flex items-center gap-1.5 px-4 py-2 text-xs font-semibold rounded-xl bg-[var(--color-text-primary)] text-[var(--background)] hover:opacity-90 disabled:opacity-50 transition-all"
              >
                <Save className="w-3.5 h-3.5" />
                <span>{isSavingOrg ? "Saving..." : "Save Workspace Profile"}</span>
              </button>
            </div>
          )}
        </form>
      </div>

      {/* Generated Raw Key Reveal Alert */}
      {createdKey && (
        <div
          role="region"
          aria-label="New API Key Generated"
          className="p-5 rounded-2xl border border-[var(--accent)]/30 bg-[var(--accent)]/5 space-y-3"
        >
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Key className="w-4 h-4 text-[var(--accent)]" />
              <h3 className="text-sm font-semibold text-[var(--color-text-primary)]">
                Copy your Ingestion API Key
              </h3>
            </div>
            <span className="text-[11px] font-medium text-amber-600 dark:text-amber-400">
              Shown only once
            </span>
          </div>
          <p className="text-xs text-[var(--color-text-secondary)]">
            Store this key securely. You will not be able to view it again. Use it in the{" "}
            <code className="font-mono px-1 py-0.5 rounded bg-[var(--surface)] text-[var(--color-text-primary)] border border-[var(--border)]">
              x-microinsight-api-key
            </code>{" "}
            HTTP header for OpenTelemetry ingestion or deployment events.
          </p>
          <div className="flex items-center gap-2">
            <input
              type="text"
              readOnly
              value={createdKey}
              aria-label="Generated API Key"
              className="flex-1 font-mono text-xs px-3.5 py-2.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] text-[var(--color-text-primary)] select-all"
            />
            <button
              onClick={handleCopyKey}
              className="flex items-center gap-1.5 px-4 py-2.5 text-xs font-semibold rounded-xl bg-[var(--color-text-primary)] text-[var(--background)] hover:opacity-90 transition-opacity"
            >
              {copiedKey ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
              <span>{copiedKey ? "Copied!" : "Copy"}</span>
            </button>
          </div>
        </div>
      )}

      {/* API Keys Management Section */}
      <div className="p-6 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h2 className="text-sm font-semibold text-[var(--color-text-primary)] flex items-center gap-2">
              <Key className="w-4 h-4 text-[var(--accent)]" />
              <span>Ingestion API Keys</span>
            </h2>
            <p className="mt-1 text-xs text-[var(--color-text-secondary)]">
              Active credentials authenticated via the unified <code className="font-mono text-[11px]">x-microinsight-api-key</code> header.
            </p>
          </div>

          <button
            onClick={fetchKeys}
            disabled={isLoadingKeys}
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] hover:bg-[var(--surface)] text-[var(--color-text-secondary)] transition-colors self-start sm:self-auto"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${isLoadingKeys ? "animate-spin" : ""}`} />
            <span>Refresh</span>
          </button>
        </div>

        {/* Generate Key Form or Member Restriction Notice */}
        {!isOwner ? (
          <div className="p-4 rounded-xl bg-slate-900/40 border border-slate-800 text-xs text-[var(--color-text-secondary)]">
            <p className="font-medium text-[var(--color-text-primary)] mb-1">Restricted Access</p>
            <p>Only organization owners can generate or revoke ingestion API keys. Active API keys are listed below for reference.</p>
          </div>
        ) : (
          <form onSubmit={handleCreateKey} className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3">
            <div className="flex-1">
              <label htmlFor="keyNameInput" className="sr-only">
                API Key Name
              </label>
              <input
                id="keyNameInput"
                type="text"
                placeholder="e.g. k8s-collector-prod"
                value={newKeyName}
                onChange={(e) => setNewKeyName(e.target.value)}
                className="w-full text-xs px-3.5 py-2.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] text-[var(--color-text-primary)] placeholder-[var(--color-text-tertiary)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]"
              />
            </div>
            <button
              type="submit"
              disabled={!newKeyName.trim() || isCreatingKey}
              className="flex items-center justify-center gap-1.5 px-4 py-2.5 text-xs font-semibold rounded-xl bg-[var(--color-text-primary)] text-[var(--background)] hover:opacity-90 disabled:opacity-50 disabled:cursor-not-allowed transition-all"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>{isCreatingKey ? "Generating..." : "Generate API Key"}</span>
            </button>
          </form>
        )}

        {/* Active Keys Table / Empty State */}
        <div className="space-y-3">
          <div className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-tertiary)]">
            Active Keys ({apiKeys.length})
          </div>

          {isLoadingKeys ? (
            <div className="p-8 text-center text-xs text-[var(--color-text-secondary)]">
              Loading API keys...
            </div>
          ) : apiKeys.length === 0 ? (
            <div className="p-8 rounded-xl border border-dashed border-[var(--border)] text-center space-y-2">
              <Key className="w-6 h-6 text-[var(--color-text-tertiary)] mx-auto" />
              <p className="text-xs font-medium text-[var(--color-text-secondary)]">
                No active ingestion API keys found.
              </p>
              <p className="text-[11px] text-[var(--color-text-tertiary)]">
                Generate an API key to begin forwarding OpenTelemetry metrics, traces, and logs.
              </p>
            </div>
          ) : (
            <div className="divide-y divide-[var(--border)] rounded-xl border border-[var(--border)] overflow-hidden">
              {apiKeys.map((k) => (
                <div
                  key={k.id}
                  className="flex items-center justify-between p-3.5 bg-[var(--surface-raised)] hover:bg-[var(--surface)] text-xs transition-colors"
                >
                  <div className="space-y-1">
                    <div className="font-semibold text-[var(--color-text-primary)]">{k.name}</div>
                    <div className="flex items-center gap-3 text-[11px] text-[var(--color-text-tertiary)] font-mono">
                      <span>Prefix: {k.key_prefix}...</span>
                      <span>Created: {new Date(k.created_at).toLocaleDateString()}</span>
                    </div>
                  </div>

                  {isOwner && (
                    <button
                      onClick={() => handleRevokeKey(k.id)}
                      className="p-1.5 text-rose-500 hover:bg-rose-500/10 rounded-lg transition-colors"
                      title="Revoke API key"
                      aria-label={`Revoke API key ${k.name}`}
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
