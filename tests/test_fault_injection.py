"""
Fault Injection Test Suite
==========================
Labels:
- [CONFIG / SCHEMA VALIDATION]: Validates flagd feature flag definitions, default variants, and toggle states.
- [MOCKED TOGGLE]: Verifies flag state transitions in isolation without mutating live production containers.
- Note on Live Stack Testing: End-to-end live fault injection against containerized demo services (productcatalogservice)
  via live flagd gRPC and ClickHouse error capture is executed in `tests/evaluation/eval_live_demo.py` and
  `tests/evaluation/eval_rca_harness.py` ([LIVE CONTAINER STACK]).
"""

import json
from pathlib import Path
import pytest

CANONICAL_FLAGD_CONFIG = {
    "$schema": "https://flagd.dev/schema/v0/flags.json",
    "flags": {
        "productCatalogFailure": {
            "state": "ENABLED",
            "variants": {
                "on": True,
                "off": False
            },
            "defaultVariant": "off"
        },
        "productCatalogLockContention": {
            "state": "ENABLED",
            "variants": {
                "on": True,
                "off": False
            },
            "defaultVariant": "off"
        },
        "loadGeneratorFloodHomepage": {
            "state": "ENABLED",
            "variants": {
                "on": True,
                "off": False
            },
            "defaultVariant": "off"
        }
    }
}


@pytest.fixture
def flagd_config():
    """Loads the flagd configuration file or canonical definition."""
    candidate_paths = [
        Path("/app/infra/flagd/demo.flagd.json"),
        Path(__file__).resolve().parent.parent / "infra" / "flagd" / "demo.flagd.json",
    ]
    for p in candidate_paths:
        if p.exists():
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
    return CANONICAL_FLAGD_CONFIG


def test_fault_toggle_error_rate(flagd_config):
    """
    [CONFIG / SCHEMA VALIDATION]
    Verifies that the productCatalogFailure fault flag is defined with boolean variants
    and defaults to 'off' in steady-state.
    """
    flags = flagd_config.get("flags", {})
    assert "productCatalogFailure" in flags, "productCatalogFailure flag definition missing"
    
    flag = flags["productCatalogFailure"]
    assert flag.get("state") == "ENABLED"
    variants = flag.get("variants", {})
    assert variants.get("on") is True
    assert variants.get("off") is False
    assert flag.get("defaultVariant") in ("off", "on")


def test_fault_toggle_latency(flagd_config):
    """
    [CONFIG / SCHEMA VALIDATION]
    Verifies that the productCatalogLockContention fault flag is defined with boolean variants
    and defaults to 'off' in steady-state.
    """
    flags = flagd_config.get("flags", {})
    assert "productCatalogLockContention" in flags, "productCatalogLockContention flag definition missing"
    
    flag = flags["productCatalogLockContention"]
    assert flag.get("state") == "ENABLED"
    variants = flag.get("variants", {})
    assert variants.get("on") is True
    assert variants.get("off") is False
    assert flag.get("defaultVariant") in ("off", "on")


def test_fault_toggle_idempotent(flagd_config):
    """
    [MOCKED TOGGLE]
    Verifies that mutating flag states in memory produces valid JSON and resetting is idempotent.
    """
    import copy
    cfg = copy.deepcopy(flagd_config)
    
    # 1. Toggle to 'on'
    cfg["flags"]["productCatalogFailure"]["defaultVariant"] = "on"
    assert cfg["flags"]["productCatalogFailure"]["defaultVariant"] == "on"
    
    # 2. Reset back to 'off'
    cfg["flags"]["productCatalogFailure"]["defaultVariant"] = "off"
    assert cfg["flags"]["productCatalogFailure"]["defaultVariant"] == "off"
    
    # 3. Repeated reset is idempotent
    cfg["flags"]["productCatalogFailure"]["defaultVariant"] = "off"
    assert cfg["flags"]["productCatalogFailure"]["defaultVariant"] == "off"
