import { execSync } from "child_process";
import * as path from "path";

const HELPER_PATH = path.resolve(__dirname, "../../../tests/e2e_db_helper.py");
const PYTHON_BIN = path.resolve(__dirname, "../../../.venv/bin/python");

async function globalTeardown() {
  console.log("Playwright Global Teardown: Purging self-contained test environment and ClickHouse mutations...");
  const out = execSync(`"${PYTHON_BIN}" "${HELPER_PATH}" cleanup-self-contained-e2e`, { encoding: "utf8" });
  console.log("Teardown output:", out.trim());
}

export default globalTeardown;
