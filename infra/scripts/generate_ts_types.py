#!/usr/bin/env python3
"""Generate TypeScript types from OpenAPI schema."""
import json
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[2]
OPENAPI_PATH = ROOT_DIR / "docs" / "openapi.json"
OUTPUT_TS_PATH = ROOT_DIR / "frontend" / "src" / "types" / "api.ts"


def map_type(prop_schema: dict) -> str:
    if "$ref" in prop_schema:
        return prop_schema["$ref"].split("/")[-1]
    
    # AnyOf / OneOf / AllOf
    for key in ("anyOf", "oneOf", "allOf"):
        if key in prop_schema:
            types = [map_type(sub) for sub in prop_schema[key]]
            return " | ".join(types)

    prop_type = prop_schema.get("type")
    if prop_type == "string":
        return "string"
    elif prop_type == "null":
        return "null"
    elif prop_type in ("integer", "number"):
        return "number"
    elif prop_type == "boolean":
        return "boolean"
    elif prop_type == "array":
        items = prop_schema.get("items", {})
        item_type = map_type(items)
        return f"{item_type}[]"
    elif prop_type == "object":
        add_props = prop_schema.get("additionalProperties")
        if add_props and isinstance(add_props, dict):
            val_type = map_type(add_props)
            return f"Record<string, {val_type}>"
        return "Record<string, unknown>"
    elif prop_schema.get("enum"):
        return " | ".join(f'"{val}"' for val in prop_schema["enum"])
    
    return "unknown"


def generate_ts_string() -> str:
    with open(OPENAPI_PATH, "r", encoding="utf-8") as f:
        schema = json.load(f)

    lines = [
        "/**",
        " * Auto-generated TypeScript definitions from MicroInsight OpenAPI Schema.",
        " * Do not edit manually. Run 'python infra/scripts/generate_ts_types.py' to regenerate.",
        " */",
        "",
    ]

    components = schema.get("components", {}).get("schemas", {})

    # 1. Enums / String unions first
    for name, s in sorted(components.items()):
        if "enum" in s:
            union_vals = " | ".join(f'"{val}"' for val in s["enum"])
            lines.append(f"export type {name} = {union_vals};")
            lines.append("")

    # 2. Interfaces
    for name, s in sorted(components.items()):
        if "enum" in s:
            continue
        
        description = s.get("description", "")
        if description:
            lines.append(f"/** {description} */")
        lines.append(f"export interface {name} {{")
        
        properties = s.get("properties", {})
        required = set(s.get("required", []))
        
        for prop_name, prop_schema in properties.items():
            prop_desc = prop_schema.get("description", "")
            if prop_desc:
                lines.append(f"  /** {prop_desc} */")
            opt = "" if prop_name in required else "?"
            ts_type = map_type(prop_schema)
            lines.append(f"  {prop_name}{opt}: {ts_type};")
        
        lines.append("}")
        lines.append("")

    return "\n".join(lines)


def generate_ts():
    ts_str = generate_ts_string()
    OUTPUT_TS_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_TS_PATH, "w", encoding="utf-8") as f:
        f.write(ts_str)
    print(f"Generated TypeScript definitions: {OUTPUT_TS_PATH}")


if __name__ == "__main__":
    generate_ts()
