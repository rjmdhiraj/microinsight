/**
 * Architectural Rule Test:
 * Guarantees that real pages under frontend/src/app/ NEVER import mock-data.
 * Any reference to mock-data in production app routes will fail this test and the build.
 */

import { describe, it, expect } from "vitest";
import fs from "fs";
import path from "path";

function findFilesRecursive(dir: string, extensions: string[]): string[] {
  let results: string[] = [];
  if (!fs.existsSync(dir)) return results;
  const list = fs.readdirSync(dir);
  for (const file of list) {
    const fullPath = path.join(dir, file);
    const stat = fs.statSync(fullPath);
    if (stat && stat.isDirectory()) {
      results = results.concat(findFilesRecursive(fullPath, extensions));
    } else {
      if (extensions.some(ext => file.endsWith(ext))) {
        results.push(fullPath);
      }
    }
  }
  return results;
}

export function checkFileForMockImports(content: string): boolean {
  // Checks for imports from mock-data, e.g.:
  // import ... from "@/lib/mock-data"
  // import ... from "../lib/mock-data"
  // import ... from "src/lib/mock-data"
  const importRegex = /import\s+(?:[\s\S]*?)\s+from\s+['"][^'"]*mock-data[^'"]*['"]/g;
  const requireRegex = /require\s*\(\s*['"][^'"]*mock-data[^'"]*['"]\s*\)/g;
  return importRegex.test(content) || requireRegex.test(content);
}

describe("App Routes Production Hygiene", () => {
  const appDir = path.resolve(__dirname, "../app");

  it("verifies no files in frontend/src/app/ import mock-data", () => {
    const appFiles = findFilesRecursive(appDir, [".ts", ".tsx", ".js", ".jsx"]);
    expect(appFiles.length).toBeGreaterThan(0);

    const violations: string[] = [];

    for (const filePath of appFiles) {
      const content = fs.readFileSync(filePath, "utf-8");
      if (checkFileForMockImports(content)) {
        violations.push(path.relative(appDir, filePath));
      }
    }

    if (violations.length > 0) {
      throw new Error(
        `Production hygiene violation! The following app pages directly import mock-data:\n` +
        violations.map(v => `  - src/app/${v}`).join("\n") +
        `\nReal pages must consume real API client methods from @/lib/api-client.`
      );
    }

    expect(violations).toEqual([]);
  });

  it("verifies no files in frontend/src/components/incident/ import mock-data", () => {
    const incidentCompDir = path.resolve(__dirname, "../components/incident");
    const compFiles = findFilesRecursive(incidentCompDir, [".ts", ".tsx", ".js", ".jsx"]);
    expect(compFiles.length).toBeGreaterThan(0);

    const violations: string[] = [];

    for (const filePath of compFiles) {
      const content = fs.readFileSync(filePath, "utf-8");
      if (checkFileForMockImports(content)) {
        violations.push(path.relative(incidentCompDir, filePath));
      }
    }

    if (violations.length > 0) {
      throw new Error(
        `Production hygiene violation! The following incident components import mock-data:\n` +
        violations.map(v => `  - src/components/incident/${v}`).join("\n") +
        `\nReal incident components must consume real API data.`
      );
    }

    expect(violations).toEqual([]);
  });

  it("asserts that the mock-import checker correctly detects illegal mock imports", () => {
    const cleanContent = `import { api } from "@/lib/api-client";\nexport default function Page() {}`;
    expect(checkFileForMockImports(cleanContent)).toBe(false);

    const dirtyContent = `import { MOCK_INCIDENT } from "@/lib/mock-data";\nexport default function Page() {}`;
    expect(checkFileForMockImports(dirtyContent)).toBe(true);

    const relativeDirtyContent = `import * as mock from "../../lib/mock-data";`;
    expect(checkFileForMockImports(relativeDirtyContent)).toBe(true);
  });
});
