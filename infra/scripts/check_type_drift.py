#!/usr/bin/env python3
"""Check whether frontend/src/types/api.ts matches the current OpenAPI schema."""
import sys
from pathlib import Path

# Add directory to path
SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from generate_ts_types import OPENAPI_PATH, OUTPUT_TS_PATH, generate_ts_string

def main():
    if not OPENAPI_PATH.exists():
        print(f"Error: {OPENAPI_PATH} does not exist", file=sys.stderr)
        sys.exit(1)

    expected_ts = generate_ts_string()
    
    if not OUTPUT_TS_PATH.exists():
        print(f"Error: {OUTPUT_TS_PATH} does not exist. Run 'python infra/scripts/generate_ts_types.py'", file=sys.stderr)
        sys.exit(1)

    with open(OUTPUT_TS_PATH, "r", encoding="utf-8") as f:
        actual_ts = f.read()

    if expected_ts.strip() != actual_ts.strip():
        print("=" * 70, file=sys.stderr)
        print("SCHEMA DRIFT DETECTED!", file=sys.stderr)
        print("frontend/src/types/api.ts does not match docs/openapi.json.", file=sys.stderr)
        print("Run 'python infra/scripts/generate_ts_types.py' to synchronize.", file=sys.stderr)
        print("=" * 70, file=sys.stderr)
        sys.exit(1)

    print("Success: TypeScript definitions in frontend/src/types/api.ts match docs/openapi.json.")
    sys.exit(0)

if __name__ == "__main__":
    main()
