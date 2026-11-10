#!/usr/bin/env python3
import json
import subprocess
import sys
from pathlib import Path

TRIVY_IMAGE = "aquasec/trivy:0.60.0"
CACHE_DIR = "/tmp/trivy-cache"

IMAGES = [
    # Core Infrastructure
    ("postgres:16-alpine", "Core DB"),
    ("clickhouse/clickhouse-server:26.8.39-alpine", "Core Telemetry DB"),
    ("redis:7.4.12-alpine", "Core Cache / Queue"),
    ("otel/opentelemetry-collector-contrib:0.165.0", "Core Ingestion Collector"),
    # Demo Images (moved to docker-compose.demo.yml)
    ("ghcr.io/open-feature/flagd@sha256:ff8a3331927805db001af431d27580a404e3dbcdcc1b94426984c46f7564d808", "Demo Feature Flagging"),
    ("ghcr.io/open-telemetry/demo@sha256:01744a4642c67ba6f51d353d3e2b7511bc720202c91996b8bee5a59caf268fc9", "Demo Product Catalog Service"),
    ("ghcr.io/open-telemetry/demo@sha256:f507fd16410775c7b84e97710ec9885ac10fa04d0a919d23c775e782dc7c7e16", "Demo Frontend UI"),
    ("ghcr.io/open-telemetry/demo@sha256:04098562da75030eac3f5d6e00dac5fd14376e8e91978963ccdf9800f0e0fbb2", "Demo Locust Load Generator"),
]

def scan_image(image_ref):
    cmd = [
        "docker", "run", "--rm",
        "-v", "/var/run/docker.sock:/var/run/docker.sock",
        "-v", f"{CACHE_DIR}:/root/.cache",
        TRIVY_IMAGE, "image",
        "--scanners", "vuln",
        "--format", "json",
        image_ref
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(f"Error scanning {image_ref}: {res.stderr}", file=sys.stderr)
        return None
    try:
        return json.loads(res.stdout)
    except Exception as e:
        print(f"Error parsing JSON for {image_ref}: {e}", file=sys.stderr)
        return None

def analyze_scan(data):
    # returns dict with os_counts, app_counts, and detailed critical/high lists
    severities = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"]
    os_counts = {s: 0 for s in severities}
    app_counts = {s: 0 for s in severities}
    critical_findings = []
    
    if not data or "Results" not in data:
        return os_counts, app_counts, critical_findings
        
    for result in data["Results"]:
        target = result.get("Target", "")
        res_class = result.get("Class", "")
        res_type = result.get("Type", "")
        
        is_os = (res_class == "os-pkgs" or res_type in ["alpine", "debian", "ubuntu", "redhat", "centos"])
        
        for vuln in result.get("Vulnerabilities", []):
            sev = vuln.get("Severity", "UNKNOWN")
            if sev not in severities:
                sev = "UNKNOWN"
            pkg = vuln.get("PkgName", "unknown")
            vid = vuln.get("VulnerabilityID", "")
            fixed = vuln.get("FixedVersion", "None")
            installed = vuln.get("InstalledVersion", "")
            title = vuln.get("Title", "")
            
            if is_os:
                os_counts[sev] += 1
            else:
                app_counts[sev] += 1
                
            if sev in ["CRITICAL", "HIGH"]:
                critical_findings.append({
                    "type": "OS" if is_os else "App/Lib",
                    "target": target,
                    "pkg": pkg,
                    "id": vid,
                    "severity": sev,
                    "installed": installed,
                    "fixed": fixed,
                    "title": title
                })
                
    return os_counts, app_counts, critical_findings

def main():
    Path(CACHE_DIR).mkdir(parents=True, exist_ok=True)
    summary_rows = []
    all_details = {}
    
    print(f"Starting Trivy Scan using {TRIVY_IMAGE}...")
    for image_ref, role in IMAGES:
        print(f"Scanning {image_ref} ({role})...")
        data = scan_image(image_ref)
        os_counts, app_counts, crit_list = analyze_scan(data)
        short_name = image_ref.split("@")[0].split("/")[-1]
        summary_rows.append({
            "image": short_name,
            "full_ref": image_ref,
            "role": role,
            "os_critical": os_counts["CRITICAL"],
            "os_high": os_counts["HIGH"],
            "os_med": os_counts["MEDIUM"],
            "app_critical": app_counts["CRITICAL"],
            "app_high": app_counts["HIGH"],
            "app_med": app_counts["MEDIUM"],
        })
        all_details[short_name] = crit_list

    # Print summary table
    print("\n" + "="*80)
    print("TRIVY VULNERABILITY SUMMARY (SPLIT OS VS APP/LIB)")
    print("="*80)
    print(f"{'Image':<28} | {'OS Crit/High/Med':<18} | {'App Crit/High/Med':<18} | Role")
    print("-" * 80)
    for row in summary_rows:
        os_str = f"{row['os_critical']} / {row['os_high']} / {row['os_med']}"
        app_str = f"{row['app_critical']} / {row['app_high']} / {row['app_med']}"
        print(f"{row['image']:<28} | {os_str:<18} | {app_str:<18} | {row['role']}")
    print("="*80)

if __name__ == "__main__":
    main()
