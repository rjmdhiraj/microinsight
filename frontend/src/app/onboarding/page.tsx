"use client";

import React, { useState, useEffect, useCallback } from "react";
import { useRouter } from "next/navigation";
import {
  Building,
  Key,
  Code2,
  Activity,
  Copy,
  Check,
  ArrowRight,
  ShieldAlert,
  Server,
  RefreshCw,
  AlertTriangle,
  Radio,
} from "lucide-react";
import { api, ApiError } from "@/lib/api-client";
import { UserMeResponse, IngestionCheckResponse } from "@/types/api";

type LanguageTab = "node" | "python" | "java" | "collector";

export default function OnboardingPage() {
  const router = useRouter();
  const [currentUser, setCurrentUser] = useState<UserMeResponse | null>(null);
  const [activeStep, setActiveStep] = useState<number>(1);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  // Step 1: Workspace
  const [workspaceName, setWorkspaceName] = useState<string>("");
  const [isUpdatingWorkspace, setIsUpdatingWorkspace] = useState<boolean>(false);

  // Step 2: API Key
  const [apiKeyName, setApiKeyName] = useState<string>("default-ingest-key");
  const [createdKey, setCreatedKey] = useState<string | null>(null);
  const [createdKeyId, setCreatedKeyId] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<boolean>(false);
  const [isGeneratingKey, setIsGeneratingKey] = useState<boolean>(false);

  // Step 3: Integration snippet language
  const [selectedLang, setSelectedLang] = useState<LanguageTab>("node");
  const [copiedSnippet, setCopiedSnippet] = useState<boolean>(false);

  // Step 4: Ingestion live check
  const [ingestionStatus, setIngestionStatus] = useState<IngestionCheckResponse | null>(null);
  const [isPolling, setIsPolling] = useState<boolean>(false);

  // Load user and workspace
  useEffect(() => {
    api.auth
      .getMe()
      .then((user) => {
        setCurrentUser(user);
        setWorkspaceName(user.org_name || "My Organization");
        setLoading(false);
      })
      .catch((err: any) => {
        if (err instanceof ApiError && err.status === 401) {
          router.replace("/login?next=/onboarding");
        } else {
          setError(err.detail || "Failed to load session.");
          setLoading(false);
        }
      });
  }, [router]);

  // Handle workspace name update
  const handleSaveWorkspace = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceName.trim()) return;
    setIsUpdatingWorkspace(true);
    setError(null);
    try {
      await api.orgs.updateCurrent({ name: workspaceName.trim() });
      setActiveStep(2);
    } catch (err: any) {
      setError(err.detail || "Failed to update workspace name.");
    } finally {
      setIsUpdatingWorkspace(false);
    }
  };

  // Handle generating API key
  const handleGenerateKey = async () => {
    if (isGeneratingKey) return;
    setIsGeneratingKey(true);
    setError(null);
    try {
      const res = await api.apikeys.create(apiKeyName.trim() || "default-ingest-key");
      setCreatedKey(res.api_key);
      setCreatedKeyId(res.id);
    } catch (err: any) {
      setError(err.detail || "Failed to generate ingestion API key.");
    } finally {
      setIsGeneratingKey(false);
    }
  };

  const handleCopyKey = () => {
    if (!createdKey) return;
    navigator.clipboard.writeText(createdKey);
    setCopiedKey(true);
    setTimeout(() => setCopiedKey(false), 2000);
  };

  // Poll ingestion check
  const pollIngestion = useCallback(async () => {
    try {
      const res = await api.onboarding.checkIngestion(createdKeyId || undefined);
      setIngestionStatus(res);
    } catch (err: any) {
      // Keep checking
    }
  }, [createdKeyId]);

  useEffect(() => {
    if (activeStep < 3) return;
    setIsPolling(true);
    pollIngestion();
    const interval = setInterval(pollIngestion, 2500);
    return () => {
      clearInterval(interval);
      setIsPolling(false);
    };
  }, [activeStep, pollIngestion]);

  const activeKeyPlaceholder = createdKey || "pk_live_your_secret_api_key_here";

  // Code snippets by language
  const snippets: Record<LanguageTab, string> = {
    node: `// OpenTelemetry Node.js Instrumentation
const { NodeSDK } = require('@opentelemetry/sdk-node');
const { OTLPTraceExporter } = require('@opentelemetry/exporter-trace-otlp-proto');
const { OTLPLogExporter } = require('@opentelemetry/exporter-logs-otlp-proto');

const sdk = new NodeSDK({
  serviceName: 'my-service',
  traceExporter: new OTLPTraceExporter({
    url: 'http://localhost:8000/v1/traces',
    headers: {
      'x-microinsight-api-key': '${activeKeyPlaceholder}',
    },
  }),
  logRecordProcessors: [
    new SimpleLogRecordProcessor(new OTLPLogExporter({
      url: 'http://localhost:8000/v1/logs',
      headers: {
        'x-microinsight-api-key': '${activeKeyPlaceholder}',
      },
    })),
  ],
});

sdk.start();`,

    python: `# OpenTelemetry Python Instrumentation
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource

resource = Resource.create({"service.name": "my-service"})
provider = TracerProvider(resource=resource)

exporter = OTLPSpanExporter(
    endpoint="http://localhost:8000/v1/traces",
    headers={"x-microinsight-api-key": "${activeKeyPlaceholder}"}
)
provider.add_span_processor(BatchSpanProcessor(exporter))
trace.set_tracer_provider(provider)

tracer = trace.get_tracer("microinsight-tracer")
with tracer.start_as_current_span("sample-request") as span:
    span.set_attribute("http.status_code", 200)
    print("Telemetry dispatched to MicroInsight Gateway!")`,

    java: `# OpenTelemetry Java Auto-Instrumentation
export OTEL_SERVICE_NAME="my-service"
export OTEL_EXPORTER_OTLP_ENDPOINT="http://localhost:8000"
export OTEL_EXPORTER_OTLP_HEADERS="x-microinsight-api-key=${activeKeyPlaceholder}"
export OTEL_EXPORTER_OTLP_PROTOCOL="http/protobuf"

# Run your Java application with the OpenTelemetry agent:
java -javaagent:opentelemetry-javaagent.jar \\
     -jar target/my-application.jar`,

    collector: `# OpenTelemetry Collector Configuration (config.yaml)
receivers:
  otlp:
    protocols:
      grpc:
        endpoint: 0.0.0.0:4317
      http:
        endpoint: 0.0.0.0:4318

processors:
  batch:
    timeout: 1s
    send_batch_size: 256

exporters:
  otlphttp/microinsight:
    endpoint: "http://backend:8000"
    headers:
      "x-microinsight-api-key": "${activeKeyPlaceholder}"

service:
  pipelines:
    traces:
      receivers: [otlp]
      processors: [batch]
      exporters: [otlphttp/microinsight]
    logs:
      receivers: [otlp]
      processors: [batch]
      exporters: [otlphttp/microinsight]
    metrics:
      receivers: [otlp]
      processors: [batch]
      exporters: [otlphttp/microinsight]`,
  };

  const handleCopySnippet = () => {
    navigator.clipboard.writeText(snippets[selectedLang]);
    setCopiedSnippet(true);
    setTimeout(() => setCopiedSnippet(false), 2000);
  };

  if (loading) {
    return (
      <div
        role="status"
        aria-live="polite"
        className="flex min-h-screen items-center justify-center bg-[var(--background)] text-[var(--color-text-primary)]"
      >
        <div className="flex flex-col items-center gap-3">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-[var(--border)] border-t-[var(--accent)]" />
          <p className="text-xs font-medium text-[var(--color-text-secondary)]">
            Loading onboarding wizard...
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[var(--background)] text-[var(--color-text-primary)] py-12 px-4 sm:px-6">
      <div className="max-w-4xl mx-auto space-y-8" role="region" aria-label="Onboarding Wizard">
        {/* Wizard Header */}
        <div className="text-center space-y-2">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full text-xs font-semibold bg-[var(--accent)]/10 text-[var(--accent)] border border-[var(--accent)]/20">
            <Radio className="w-3.5 h-3.5 animate-pulse" />
            <span>MicroInsight Quickstart</span>
          </div>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight text-[var(--color-text-primary)]">
            Set Up Your Telemetry Pipeline
          </h1>
          <p className="text-sm text-[var(--color-text-secondary)] max-w-xl mx-auto">
            Connect your services with OpenTelemetry to unlock automated anomaly detection, service topology maps, and root cause analysis.
          </p>
        </div>

        {/* Global Error Banner */}
        {error && (
          <div
            role="alert"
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

        {/* Wizard Steps Stepper */}
        <div className="grid grid-cols-4 gap-2 border-b border-[var(--border)] pb-4 text-center">
          {[
            { step: 1, label: "Workspace", icon: Building },
            { step: 2, label: "API Key", icon: Key },
            { step: 3, label: "Instrumentation", icon: Code2 },
            { step: 4, label: "Verify Data", icon: Activity },
          ].map(({ step, label, icon: Icon }) => (
            <button
              key={step}
              onClick={() => setActiveStep(step)}
              className={`flex flex-col items-center gap-1.5 py-2 px-1 rounded-xl text-xs font-semibold transition-all ${
                activeStep === step
                  ? "text-[var(--accent)] bg-[var(--surface-raised)] border border-[var(--border)]"
                  : activeStep > step
                  ? "text-emerald-500 hover:text-emerald-400"
                  : "text-[var(--color-text-tertiary)] hover:text-[var(--color-text-secondary)]"
              }`}
            >
              <div className="flex items-center gap-1.5">
                <Icon className="w-4 h-4" />
                <span className="hidden sm:inline">{label}</span>
              </div>
              <div className="text-[10px] text-[var(--color-text-tertiary)] font-mono">
                Step {step}
              </div>
            </button>
          ))}
        </div>

        {/* STEP 1: Workspace Setup */}
        {activeStep === 1 && (
          <div className="p-6 sm:p-8 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-6">
            <div className="space-y-1">
              <h2 className="text-base font-semibold text-[var(--color-text-primary)] flex items-center gap-2">
                <Building className="w-5 h-5 text-[var(--accent)]" />
                <span>Organization & Workspace</span>
              </h2>
              <p className="text-xs text-[var(--color-text-secondary)]">
                Confirm your organization name for tenant-isolated telemetry storage.
              </p>
            </div>

            <form onSubmit={handleSaveWorkspace} className="space-y-4 max-w-lg">
              <div className="space-y-1.5">
                <label htmlFor="ws-name" className="block text-xs font-semibold text-[var(--color-text-primary)]">
                  Workspace Display Name
                </label>
                <input
                  id="ws-name"
                  type="text"
                  required
                  value={workspaceName}
                  onChange={(e) => setWorkspaceName(e.target.value)}
                  className="w-full text-xs px-3.5 py-2.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] text-[var(--color-text-primary)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]"
                />
              </div>

              <div className="flex justify-end pt-2">
                <button
                  type="submit"
                  disabled={isUpdatingWorkspace || !workspaceName.trim()}
                  className="flex items-center gap-2 px-5 py-2.5 text-xs font-semibold rounded-xl bg-[var(--color-text-primary)] text-[var(--background)] hover:opacity-90 disabled:opacity-50 transition-all"
                >
                  <span>Continue to API Key</span>
                  <ArrowRight className="w-4 h-4" />
                </button>
              </div>
            </form>
          </div>
        )}

        {/* STEP 2: Ingestion API Key */}
        {activeStep === 2 && (
          <div className="p-6 sm:p-8 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-6">
            <div className="space-y-1">
              <h2 className="text-base font-semibold text-[var(--color-text-primary)] flex items-center gap-2">
                <Key className="w-5 h-5 text-[var(--accent)]" />
                <span>Generate Ingestion API Key</span>
              </h2>
              <p className="text-xs text-[var(--color-text-secondary)]">
                API keys authenticate OpenTelemetry collectors and SDKs via the <code className="font-mono text-[11px]">x-microinsight-api-key</code> header.
              </p>
            </div>

            {!createdKey ? (
              <div className="space-y-4 max-w-lg">
                <div className="space-y-1.5">
                  <label htmlFor="key-name" className="block text-xs font-semibold text-[var(--color-text-primary)]">
                    API Key Label
                  </label>
                  <input
                    id="key-name"
                    type="text"
                    value={apiKeyName}
                    onChange={(e) => setApiKeyName(e.target.value)}
                    className="w-full text-xs px-3.5 py-2.5 rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] text-[var(--color-text-primary)] focus:outline-none focus:ring-2 focus:ring-[var(--accent)]"
                  />
                </div>

                <button
                  onClick={handleGenerateKey}
                  disabled={isGeneratingKey}
                  className="flex items-center gap-2 px-5 py-2.5 text-xs font-semibold rounded-xl bg-[var(--color-text-primary)] text-[var(--background)] hover:opacity-90 disabled:opacity-50 transition-all"
                >
                  <span>{isGeneratingKey ? "Generating Key..." : "Generate API Key"}</span>
                  <ArrowRight className="w-4 h-4" />
                </button>
              </div>
            ) : (
              <div className="space-y-4">
                <div className="p-5 rounded-2xl border border-[var(--accent)]/30 bg-[var(--accent)]/5 space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold text-[var(--color-text-primary)]">
                      Copy your Ingestion API Key
                    </span>
                    <span className="text-[11px] font-medium text-amber-600 dark:text-amber-400">
                      Shown only once
                    </span>
                  </div>
                  <p className="text-xs text-[var(--color-text-secondary)]">
                    Copy and store this secret key safely. It will not be shown again.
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

                <div className="flex justify-end pt-2">
                  <button
                    onClick={() => setActiveStep(3)}
                    className="flex items-center gap-2 px-5 py-2.5 text-xs font-semibold rounded-xl bg-[var(--color-text-primary)] text-[var(--background)] hover:opacity-90 transition-all"
                  >
                    <span>Continue to Instrumentation</span>
                    <ArrowRight className="w-4 h-4" />
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {/* STEP 3 & 4: Instrumentation Code & Live Ingestion Status */}
        {activeStep >= 3 && (
          <div className="space-y-6">
            {/* Instrumentation Snippet Selector */}
            <div className="p-6 sm:p-8 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                  <h2 className="text-base font-semibold text-[var(--color-text-primary)] flex items-center gap-2">
                    <Code2 className="w-5 h-5 text-[var(--accent)]" />
                    <span>Choose Your Language or Runtime</span>
                  </h2>
                  <p className="text-xs text-[var(--color-text-secondary)]">
                    Copy the snippet below into your application or Collector pipeline.
                  </p>
                </div>

                {/* Language Picker Tabs */}
                <div className="flex items-center gap-1 p-1 rounded-xl bg-[var(--surface-raised)] border border-[var(--border)] self-start sm:self-auto">
                  {(
                    [
                      { id: "node", label: "Node.js" },
                      { id: "python", label: "Python" },
                      { id: "java", label: "Java" },
                      { id: "collector", label: "OTel Collector" },
                    ] as { id: LanguageTab; label: string }[]
                  ).map(({ id, label }) => (
                    <button
                      key={id}
                      onClick={() => setSelectedLang(id)}
                      className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                        selectedLang === id
                          ? "bg-[var(--background)] text-[var(--color-text-primary)] shadow-sm font-semibold"
                          : "text-[var(--color-text-secondary)] hover:text-[var(--color-text-primary)]"
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Code Snippet Box */}
              <div className="relative rounded-xl border border-[var(--border)] bg-slate-950 text-slate-100 overflow-hidden font-mono text-xs">
                <div className="flex items-center justify-between px-4 py-2 bg-slate-900 border-b border-slate-800 text-[11px] text-slate-400">
                  <div className="flex items-center gap-2">
                    <Server className="w-3.5 h-3.5" />
                    <span>
                      {selectedLang === "node"
                        ? "instrumentation.js"
                        : selectedLang === "python"
                        ? "tracer.py"
                        : selectedLang === "java"
                        ? "java-agent.sh"
                        : "otel-collector-config.yaml"}
                    </span>
                  </div>
                  <button
                    onClick={handleCopySnippet}
                    className="flex items-center gap-1 px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 transition-colors"
                  >
                    {copiedSnippet ? <Check className="w-3 h-3 text-emerald-400" /> : <Copy className="w-3 h-3" />}
                    <span>{copiedSnippet ? "Copied" : "Copy snippet"}</span>
                  </button>
                </div>
                <pre className="p-4 overflow-x-auto text-slate-200 leading-relaxed">
                  <code>{snippets[selectedLang]}</code>
                </pre>
              </div>
            </div>

            {/* Live Ingestion Status Panel */}
            <div
              role="region"
              aria-label="Live Ingestion Status"
              className="p-6 sm:p-8 rounded-2xl border border-[var(--border)] bg-[var(--surface)] space-y-6"
            >
              <div className="flex items-center justify-between">
                <div className="space-y-1">
                  <h3 className="text-base font-semibold text-[var(--color-text-primary)] flex items-center gap-2">
                    <Activity className="w-5 h-5 text-[var(--accent)]" />
                    <span>Live Ingestion Monitor</span>
                  </h3>
                  <p className="text-xs text-[var(--color-text-secondary)]">
                    Polling endpoint <code className="font-mono text-[11px]">/onboarding/ingestion-check</code>
                  </p>
                </div>

                <div className="flex items-center gap-2">
                  <span className="flex h-2.5 w-2.5 relative">
                    <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-[var(--accent)] opacity-75" />
                    <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-[var(--accent)]" />
                  </span>
                  <span className="text-xs font-mono text-[var(--color-text-secondary)]">
                    Live
                  </span>
                </div>
              </div>

              {/* Status Rendering Matrix */}
              {ingestionStatus?.status === "wrong_key" && (
                <div
                  role="alert"
                  className="p-5 rounded-2xl border border-rose-500/30 bg-rose-500/10 text-rose-600 dark:text-rose-400 space-y-2"
                >
                  <div className="flex items-center gap-2 font-semibold text-xs">
                    <ShieldAlert className="w-4 h-4 shrink-0" />
                    <span>Authentication Failed</span>
                  </div>
                  <p className="text-xs text-[var(--color-text-primary)]">
                    {ingestionStatus.message}
                  </p>
                  <p className="text-[11px] text-[var(--color-text-secondary)]">
                    Check that your <code className="font-mono">x-microinsight-api-key</code> header matches the generated key above and is not revoked.
                  </p>
                </div>
              )}

              {ingestionStatus?.status === "data_without_service_name" && (
                <div
                  role="alert"
                  className="p-5 rounded-2xl border border-amber-500/30 bg-amber-500/10 text-amber-950 dark:text-amber-100 space-y-2"
                >
                  <div className="flex items-center gap-2 font-semibold text-xs text-amber-600 dark:text-amber-400">
                    <AlertTriangle className="w-4 h-4 shrink-0" />
                    <span>Service Name Missing (unknown_service)</span>
                  </div>
                  <p className="text-xs">{ingestionStatus.message}</p>
                  <p className="text-[11px] text-[var(--color-text-secondary)]">
                    Set resource attribute <code className="font-mono">service.name</code> or environment variable <code className="font-mono">OTEL_SERVICE_NAME</code> in your service deployment.
                  </p>
                </div>
              )}

              {ingestionStatus?.status === "data_without_trace_links" && (
                <div
                  role="alert"
                  className="p-5 rounded-2xl border border-amber-500/30 bg-amber-500/10 text-amber-950 dark:text-amber-100 space-y-2"
                >
                  <div className="flex items-center gap-2 font-semibold text-xs text-amber-600 dark:text-amber-400">
                    <AlertTriangle className="w-4 h-4 shrink-0" />
                    <span>Missing Trace Context Propagation</span>
                  </div>
                  <p className="text-xs">{ingestionStatus.message}</p>
                  <p className="text-[11px] text-[var(--color-text-secondary)]">
                    Ensure trace headers (<code className="font-mono">traceparent</code>) are injected on outgoing HTTP/RPC calls between services.
                  </p>
                </div>
              )}

              {ingestionStatus?.status === "success" && (
                <div
                  role="status"
                  className="p-5 rounded-2xl border border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 space-y-4"
                >
                  <div className="flex items-center gap-2 font-semibold text-xs">
                    <Check className="w-4 h-4 shrink-0" />
                    <span>Telemetry Connected Successfully!</span>
                  </div>
                  <p className="text-xs text-[var(--color-text-primary)]">
                    {ingestionStatus.message}
                  </p>

                  {ingestionStatus.services && ingestionStatus.services.length > 0 && (
                    <div className="space-y-1.5">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--color-text-secondary)]">
                        Discovered Services ({ingestionStatus.services.length}):
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {ingestionStatus.services.map((svc) => (
                          <span
                            key={svc}
                            className="px-2.5 py-1 rounded-lg text-xs font-mono font-medium border border-emerald-500/20 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                          >
                            {svc}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  <div className="pt-2">
                    <button
                      onClick={() => router.push("/")}
                      className="flex items-center gap-2 px-5 py-2.5 text-xs font-semibold rounded-xl bg-emerald-600 text-white hover:bg-emerald-700 transition-colors"
                    >
                      <span>Proceed to Dashboard</span>
                      <ArrowRight className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              )}

              {(!ingestionStatus || ingestionStatus?.status === "no_data_yet") && (
                <div
                  role="status"
                  className="p-6 rounded-2xl border border-dashed border-[var(--border)] text-center space-y-3"
                >
                  <div className="w-10 h-10 rounded-full bg-[var(--surface-raised)] border border-[var(--border)] flex items-center justify-center mx-auto text-[var(--accent)]">
                    <RefreshCw className="w-5 h-5 animate-spin" />
                  </div>
                  <div>
                    <p className="text-xs font-semibold text-[var(--color-text-primary)]">
                      Waiting for first telemetry data...
                    </p>
                    <p className="text-[11px] text-[var(--color-text-secondary)] mt-1">
                      Run the instrumentation snippet above. Once spans or metrics arrive at the ingest gateway, this panel will update automatically.
                    </p>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
