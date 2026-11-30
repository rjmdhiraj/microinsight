import { execSync } from "child_process";
import * as path from "path";
import * as fs from "fs";

const HELPER_PATH = path.resolve(__dirname, "../../../tests/e2e_db_helper.py");
const localVenv = path.resolve(__dirname, "../../../.venv/bin/python");
const PYTHON_BIN = process.env.PYTHON_BIN || (fs.existsSync(localVenv) ? localVenv : "python3");

async function globalSetup() {
  console.log("Playwright Global Setup: Seeding self-contained test environment via real OTLP pipeline...");
  const out = execSync(`"${PYTHON_BIN}" "${HELPER_PATH}" seed-self-contained-e2e`, { encoding: "utf8" });
  console.log("Seed output:", out.trim());
}

export default globalSetup;
