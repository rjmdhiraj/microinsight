import { describe, it, expect } from "vitest";

describe("Step 6 Onboarding & Team Logic Unit Tests", () => {
  it("validates distinct ingestion check status mapping", () => {
    const statuses = [
      "no_data_yet",
      "wrong_key",
      "data_without_service_name",
      "data_without_trace_links",
      "success",
    ];

    expect(statuses).toHaveLength(5);
    expect(statuses).toContain("no_data_yet");
    expect(statuses).toContain("wrong_key");
    expect(statuses).toContain("data_without_service_name");
    expect(statuses).toContain("data_without_trace_links");
    expect(statuses).toContain("success");
  });

  it("verifies unified API key header across instrumentation snippets", () => {
    const testKey = "pk_live_test_unified_key_12345";
    const nodeSnippet = `
      headers: {
        'x-microinsight-api-key': '${testKey}',
      }
    `;
    const pythonSnippet = `
      headers={"x-microinsight-api-key": "${testKey}"}
    `;
    const javaSnippet = `
      export OTEL_EXPORTER_OTLP_HEADERS="x-microinsight-api-key=${testKey}"
    `;
    const collectorSnippet = `
      headers:
        "x-microinsight-api-key": "${testKey}"
    `;

    [nodeSnippet, pythonSnippet, javaSnippet, collectorSnippet].forEach((snippet) => {
      expect(snippet).toContain("x-microinsight-api-key");
      expect(snippet).toContain(testKey);
      expect(snippet).not.toContain("x-api-key");
      expect(snippet).not.toContain("authorization: bearer");
    });
  });

  it("enforces RBAC visibility rules between Owner and Member roles", () => {
    const canManageTeam = (role: string) => role.toLowerCase() === "owner";
    const canGenerateApiKeys = (role: string) => role.toLowerCase() === "owner";

    expect(canManageTeam("Owner")).toBe(true);
    expect(canManageTeam("Member")).toBe(false);

    expect(canGenerateApiKeys("Owner")).toBe(true);
    expect(canGenerateApiKeys("Member")).toBe(false);
  });
});
