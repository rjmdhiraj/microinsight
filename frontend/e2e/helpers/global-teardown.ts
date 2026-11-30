import { execSync } from "child_process";
import * as path from "path";
import * as fs from "fs";

const HELPER_PATH = path.resolve(__dirname, "../../../tests/e2e_db_helper.py");
const localVenv = path.resolve(__dirname, "../../../.venv/bin/python");
const PYTHON_BIN = process.env.PYTHON_BIN || (fs.existsSync(localVenv) ? localVenv : "python3");

async function globalTeardown() {
  console.log("Playwright Global Teardown: Purging self-contained test environment and ClickHouse mutations...");
  const out = execSync(`"${PYTHON_BIN}" "${HELPER_PATH}" cleanup-self-contained-e2e`, { encoding: "utf8" });
  console.log("Teardown output:", out.trim());
}

export default globalTeardown;
