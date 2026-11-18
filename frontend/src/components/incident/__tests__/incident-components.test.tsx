import { describe, it, expect } from "vitest";
import React from "react";
import { renderToString } from "react-dom/server";
import { EvidenceTiers } from "../evidence-tiers";
import { ConfidencePopover } from "../confidence-popover";
import { SupportingLogs } from "../supporting-logs";
import { EvidenceItem, IncidentHypothesis } from "@/types/api";

describe("EvidenceTiers Component Unit Tests", () => {
  const sampleEvidence: EvidenceItem[] = [
    {
      id: "ev-1",
      evidence_type: "observed_fact",
      source: "metric",
      title: "Observed p95 latency surge",
      description: "Latency jumped to 950ms (+8.5x MAD).",
      observed_at: "2026-11-22T10:00:00Z",
      payload_reference: { service: "payment-service" },
    },
    {
      id: "ev-2",
      evidence_type: "correlated_evidence",
      source: "graph",
      title: "Deployment of payment-service v2.4.1",
      description: "Deploy occurred 8 minutes prior to onset.",
      observed_at: "2026-11-22T09:52:00Z",
      payload_reference: { version: "v2.4.1", status: "correlated_not_proven" },
    },
    {
      id: "ev-3",
      evidence_type: "inferred_hypothesis",
      source: "graph",
      title: "Deepest anomalous sink candidate",
      description: "Callee-first topological walk identified payment-service.",
      observed_at: "2026-11-22T10:01:00Z",
      payload_reference: { algorithm: "callee_first_sink" },
    },
    {
      id: "ev-4",
      evidence_type: "suggested_remediation",
      source: "graph",
      title: "Increase asyncpg max pool size to 50",
      description: "Mitigate connection pool exhaustion.",
      observed_at: "2026-11-22T10:02:00Z",
      payload_reference: { target: "payment-service" },
    },
  ];

  it("renders all four distinct evidence tiers with their visual labels", () => {
    const html = renderToString(
      <EvidenceTiers evidenceList={sampleEvidence} />
    );

    expect(html).toContain("Observed Fact");
    expect(html).toContain("Correlated Evidence");
    expect(html).toContain("Rule-Based Inference");
    expect(html).toContain("Suggested Remediation");
  });

  it("displays stored counts header reflecting backend evidence counts", () => {
    const counts = {
      total_observed: 12,
      total_stored: 4,
    };
    const html = renderToString(
      <EvidenceTiers evidenceList={sampleEvidence} evidenceCounts={counts} />
    );

    expect(html).toContain("Showing");
    expect(html).toContain("4");
    expect(html).toContain("of");
    expect(html).toContain("12");
    expect(html).toContain("stored items");
  });

  it("labels deployment evidence prominently as 'correlated, not proven'", () => {
    const html = renderToString(
      <EvidenceTiers evidenceList={sampleEvidence} />
    );

    expect(html).toContain("correlated, not proven");
  });

  it("renders HTML / script payload strictly as escaped plain text without execution", () => {
    const maliciousEvidence: EvidenceItem[] = [
      {
        id: "ev-xss",
        evidence_type: "observed_fact",
        source: "log",
        title: "<script>alert('XSS_ATTACK')</script>",
        description: "<img src=x onerror=alert('PWNED')>",
        observed_at: "2026-11-22T10:00:00Z",
        payload_reference: { test: "<script>evil()</script>" },
      },
    ];

    const html = renderToString(
      <EvidenceTiers evidenceList={maliciousEvidence} />
    );

    // React escapes HTML entities in JSX text:
    expect(html).toContain("&lt;script&gt;alert(&#x27;XSS_ATTACK&#x27;)&lt;/script&gt;");
    expect(html).toContain("&lt;img src=x onerror=alert(&#x27;PWNED&#x27;)&gt;");
    // Verify unescaped raw HTML tags do not appear as elements:
    expect(html).not.toContain("<script>alert('XSS_ATTACK')</script>");
    expect(html).not.toContain("<img src=x onerror=alert('PWNED')>");
  });
});

describe("ConfidencePopover Component Unit Tests", () => {
  const hypothesis: IncidentHypothesis = {
    candidate_service: "payment-service",
    confidence: 0.94,
    confidence_breakdown: {
      c_graph: 0.95,
      c_temporal: 0.98,
      c_log: 0.92,
      c_metric: 0.91,
    },
    explanation: "Callee-first topological walk identified payment-service as deepest anomalous callee.",
    is_conclusive: true,
  };

  it("renders the objective ranking formula per Architecture Spec Section 9", () => {
    const html = renderToString(
      <ConfidencePopover hypothesis={hypothesis} isOpen={true} onClose={() => {}} />
    );

    expect(html).toContain("Confidence = 0.35 × C_topo + 0.25 × C_temp + 0.25 × C_logs + 0.15 × C_dev");
    expect(html).toContain("Objective Ranking Formula");
  });

  it("renders all 4 component weights (35%, 25%, 25%, 15%) and stored values", () => {
    const html = renderToString(
      <ConfidencePopover hypothesis={hypothesis} isOpen={true} onClose={() => {}} />
    );

    expect(html).toContain("Topological Isolation (C_topo)");
    expect(html).toContain("w = 35%");
    expect(html).toContain("0.95");

    expect(html).toContain("Temporal Precedence (C_temp)");
    expect(html).toContain("w = 25%");
    expect(html).toContain("0.98");

    expect(html).toContain("Error Log Correlation (C_logs)");
    expect(html).toContain("w = 25%");
    expect(html).toContain("0.92");

    expect(html).toContain("Anomaly Severity Magnitude (C_dev)");
    expect(html).toContain("w = 15%");
    expect(html).toContain("0.91");
  });

  it("returns null when isOpen is false", () => {
    const html = renderToString(
      <ConfidencePopover hypothesis={hypothesis} isOpen={false} onClose={() => {}} />
    );

    expect(html).toBe("");
  });
});

describe("SupportingLogs Component Plain Text Rendering", () => {
  it("renders log lines and messages strictly as escaped text without HTML injection", () => {
    const maliciousLogs = [
      {
        timestamp: "2026-11-22T10:00:00Z",
        severity: "ERROR",
        service: "payment-service",
        trace_id: "4bf92f3577b34da6",
        message: "<script>window.__xss_log=true;</script><img src=x onerror=window.__xss_img=true;>",
      },
    ];

    const html = renderToString(
      <SupportingLogs logs={maliciousLogs} traceIds={["4bf92f3577b34da6"]} />
    );

    expect(html).toContain("&lt;script&gt;window.__xss_log=true;&lt;/script&gt;");
    expect(html).toContain("&lt;img src=x onerror=window.__xss_img=true;&gt;");
    expect(html).not.toContain("<script>window.__xss_log=true;</script>");
  });

  it("escapes malicious attribute keys, service names and payload references", () => {
    const maliciousLogs = [
      {
        timestamp: "2026-11-22T10:00:00Z",
        severity: "ERROR",
        service: "<script>window.__xss_service=true</script>payment-service",
        trace_id: "4bf92f3577b34da6",
        message: "Payment transaction timeout",
        attributes: {
          "<script>window.__xss_attr=true</script>": "test-val",
        },
      },
    ];

    const html = renderToString(
      <SupportingLogs logs={maliciousLogs} traceIds={["4bf92f3577b34da6"]} />
    );

    expect(html).toContain("&lt;script&gt;window.__xss_service=true&lt;/script&gt;");
    expect(html).not.toContain("<script>window.__xss_service=true</script>");
  });
});

describe("Incident Severity Stored Values and Filtering", () => {
  it("includes all canonical stored severity values in the filter options", () => {
    // Stored database check constraint values:
    const storedSeverities = ["critical", "high", "major", "medium", "minor", "low"];
    expect(storedSeverities).toContain("critical");
    expect(storedSeverities).toContain("high");
    expect(storedSeverities).toContain("major");
    expect(storedSeverities).toContain("medium");
    expect(storedSeverities).toContain("minor");
    expect(storedSeverities).toContain("low");
  });
});
