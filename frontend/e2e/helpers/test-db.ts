import { execSync } from "child_process";
import * as path from "path";
import * as fs from "fs";

const HELPER_PATH = path.resolve(__dirname, "../../../tests/e2e_db_helper.py");
const localVenv = path.resolve(__dirname, "../../../.venv/bin/python");
const PYTHON_BIN = process.env.PYTHON_BIN || (fs.existsSync(localVenv) ? localVenv : "python3");

function runHelper(command: string): any {
  const fullCmd = `"${PYTHON_BIN}" "${HELPER_PATH}" ${command}`;
  const out = execSync(fullCmd, { encoding: "utf8" });
  try {
    return JSON.parse(out.trim());
  } catch {
    return out.trim();
  }
}

export const testDb = {
  clearOutbox() {
    return runHelper("clear-outbox");
  },

  getLatestEmail(email: string): { to_email: string; subject: string; body: string; token?: string } | null {
    const res = runHelper(`get-latest-email "${email}"`);
    if (res?.status === "ok" && res.email) {
      return res.email;
    }
    return null;
  },

  clearLockout(email: string) {
    return runHelper(`clear-lockout "${email}"`);
  },

  expireToken(email: string, tokenType = "email_verify") {
    return runHelper(`expire-token "${email}" --type "${tokenType}"`);
  },

  cleanupById(orgId?: string | null, userIds: string[] = [], orgIds: string[] = []) {
    const orgArg = orgId ? `--org-id "${orgId}"` : "";
    const orgsArgs = orgIds.length > 0 ? `--org-ids ${orgIds.map((o) => `"${o}"`).join(" ")}` : "";
    const userArgs = userIds.length > 0 ? `--user-ids ${userIds.map((u) => `"${u}"`).join(" ")}` : "";
    return runHelper(`cleanup-by-id ${orgArg} ${orgsArgs} ${userArgs}`.trim());
  },

  getBaselineCounts(): { users_count: number; orgs_count: number } {
    const res = runHelper("baseline-counts");
    return {
      users_count: res.users_count ?? 0,
      orgs_count: res.orgs_count ?? 0,
    };
  },

  getUserId(email: string): string | null {
    const res = runHelper(`get-user-id "${email}"`);
    if (res?.status === "ok" && res.user_id) {
      return res.user_id;
    }
    return null;
  },

  seedTestOrg(options: {
    orgName: string;
    orgSlug: string;
    ownerEmail: string;
    ownerPwd: string;
    memberEmail: string;
    memberPwd: string;
  }) {
    return runHelper(
      `seed-test-org "${options.orgName}" "${options.orgSlug}" "${options.ownerEmail}" "${options.ownerPwd}" "${options.memberEmail}" "${options.memberPwd}"`
    );
  },

  sendOtlpSpans(apiKey: string, serviceName = "ecommerce-checkout") {
    return runHelper(`send-otlp "${apiKey}" --service "${serviceName}"`);
  },
};
