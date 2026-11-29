import { execSync } from "child_process";
import * as path from "path";

const HELPER_PATH = path.resolve(__dirname, "../../../tests/e2e_db_helper.py");
const PYTHON_BIN = path.resolve(__dirname, "../../../.venv/bin/python");

async function globalSetup() {
  console.log("Playwright Global Setup: Seeding self-contained test environment via real OTLP pipeline...");
  const out = execSync(`"${PYTHON_BIN}" "${HELPER_PATH}" seed-self-contained-e2e`, { encoding: "utf8" });
  console.log("Seed output:", out.trim());
}

export default globalSetup;
