import time
from datetime import datetime, timezone
from typing import List, Dict, Any, Tuple
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest
from opentelemetry.proto.common.v1.common_pb2 import AnyValue, KeyValue
from app.ingest.redaction import redact_and_truncate_attributes


SPAN_KIND_MAP = {
    0: "UNSPECIFIED",
    1: "INTERNAL",
    2: "SERVER",
    3: "CLIENT",
    4: "PRODUCER",
    5: "CONSUMER",
}

STATUS_CODE_MAP = {
    0: "UNSET",
    1: "OK",
    2: "ERROR",
}


def extract_any_value(val: AnyValue) -> Any:
    """Extracts Python native value from an OTLP AnyValue protobuf message."""
    field = val.WhichOneof("value")
    if field == "string_value":
        return val.string_value
    elif field == "bool_value":
        return val.bool_value
    elif field == "int_value":
        return val.int_value
    elif field == "double_value":
        return val.double_value
    elif field == "bytes_value":
        return val.bytes_value.hex()
    elif field == "array_value":
        return [extract_any_value(elem) for elem in val.array_value.values]
    elif field == "kvlist_value":
        return {kv.key: extract_any_value(kv.value) for kv in val.kvlist_value.values}
    return ""


def extract_attributes(kv_list: List[KeyValue]) -> Dict[str, Any]:
    """Converts a repeated KeyValue OTLP protobuf to a Python dictionary."""
    result = {}
    for kv in kv_list:
        result[kv.key] = extract_any_value(kv.value)
    return result


def format_timestamp_ns(nano_ts: int) -> str:
    """Formats nanosecond unix timestamp into ClickHouse DateTime64(9, 'UTC') string."""
    if not nano_ts:
        nano_ts = int(time.time() * 1e9)
    sec = nano_ts // 1_000_000_000
    rem_ns = nano_ts % 1_000_000_000
    dt = datetime.fromtimestamp(sec, tz=timezone.utc)
    return dt.strftime("%Y-%m-%d %H:%M:%S") + f".{rem_ns:09d}"


def format_timestamp_ms(nano_ts: int) -> str:
    """Formats nanosecond timestamp into ClickHouse DateTime64(3, 'UTC') string."""
    if not nano_ts:
        nano_ts = int(time.time() * 1e9)
    sec = nano_ts // 1_000_000_000
    rem_ms = (nano_ts % 1_000_000_000) // 1_000_000
    dt = datetime.fromtimestamp(sec, tz=timezone.utc)
    return dt.strftime("%Y-%m-%d %H:%M:%S") + f".{rem_ms:03d}"


def parse_otlp_traces(data: bytes, org_id: str) -> List[Dict[str, Any]]:
    """
    Parses binary OTLP ExportTraceServiceRequest protobuf, stamps authenticated org_id,
    and returns a list of dictionaries matching ClickHouse otel_spans schema.
    """
    req = ExportTraceServiceRequest()
    req.ParseFromString(data)

    spans_rows = []
    for resource_span in req.resource_spans:
        res_attrs = extract_attributes(resource_span.resource.attributes)
        service_name = res_attrs.get("service.name", "unknown-service")

        for scope_span in resource_span.scope_spans:
            for span in scope_span.spans:
                # 1. Trace, span, parent IDs
                trace_id = span.trace_id.hex() if span.trace_id else ""
                span_id = span.span_id.hex() if span.span_id else ""
                parent_span_id = span.parent_span_id.hex() if span.parent_span_id else ""

                # 2. Timing & Duration
                start_time_str = format_timestamp_ns(span.start_time_unix_nano)
                end_time_str = format_timestamp_ns(span.end_time_unix_nano)
                duration_ns = max(0, span.end_time_unix_nano - span.start_time_unix_nano)

                # 3. Kind & Status
                span_kind = SPAN_KIND_MAP.get(span.kind, "UNSPECIFIED")
                status_code = STATUS_CODE_MAP.get(span.status.code, "UNSET")
                status_message = span.status.message or ""

                # 4. Attributes: combine resource and span attributes, then redact
                raw_attrs = {**res_attrs, **extract_attributes(span.attributes)}
                # Explicit server-side stamping: overwrite any client-supplied org_id attribute
                raw_attrs["org_id"] = org_id
                cleaned_attrs = redact_and_truncate_attributes(raw_attrs)

                # 5. Events
                ev_timestamps = []
                ev_names = []
                ev_attributes = []
                for ev in span.events:
                    ev_timestamps.append(format_timestamp_ns(ev.time_unix_nano))
                    ev_names.append(ev.name[:255] if ev.name else "")
                    ev_attrs = redact_and_truncate_attributes(extract_attributes(ev.attributes))
                    ev_attributes.append(ev_attrs)

                row = {
                    "org_id": org_id,
                    "start_time": start_time_str,
                    "service_name": service_name,
                    "status_code": status_code,
                    "trace_id": trace_id,
                    "span_id": span_id,
                    "parent_span_id": parent_span_id,
                    "span_name": span.name or "unnamed_span",
                    "span_kind": span_kind,
                    "end_time": end_time_str,
                    "duration_ns": duration_ns,
                    "status_message": status_message,
                    "attributes": cleaned_attrs,
                    "events.timestamp": ev_timestamps,
                    "events.name": ev_names,
                    "events.attributes": ev_attributes,
                }
                spans_rows.append(row)

    return spans_rows


def parse_otlp_logs(data: bytes, org_id: str) -> List[Dict[str, Any]]:
    """
    Parses binary OTLP ExportLogsServiceRequest protobuf, stamps authenticated org_id,
    and returns a list of dictionaries matching ClickHouse otel_logs schema.
    """
    req = ExportLogsServiceRequest()
    req.ParseFromString(data)

    logs_rows = []
    for resource_log in req.resource_logs:
        res_attrs = extract_attributes(resource_log.resource.attributes)
        service_name = res_attrs.get("service.name", "unknown-service")
        cleaned_res = redact_and_truncate_attributes(res_attrs)

        for scope_log in resource_log.scope_logs:
            for log_record in scope_log.log_records:
                timestamp_str = format_timestamp_ns(log_record.time_unix_nano)
                obs_timestamp_str = format_timestamp_ns(log_record.observed_time_unix_nano or log_record.time_unix_nano)

                trace_id = log_record.trace_id.hex() if log_record.trace_id else ""
                span_id = log_record.span_id.hex() if log_record.span_id else ""
                severity_number = log_record.severity_number or 9  # default INFO
                severity_text = log_record.severity_text or "INFO"

                # Body
                body_val = extract_any_value(log_record.body)
                body_str = str(body_val) if body_val else ""

                # Attributes: redact before truncate
                raw_attrs = extract_attributes(log_record.attributes)
                raw_attrs["org_id"] = org_id
                cleaned_attrs = redact_and_truncate_attributes(raw_attrs)

                # Fallback service_name from filelog attribute (e.g. productcatalogservice.log)
                effective_service = service_name
                if effective_service == "unknown-service":
                    fname = (
                        raw_attrs.get("log.file.name")
                        or res_attrs.get("log.file.name")
                        or raw_attrs.get("file.name")
                        or res_attrs.get("file.name")
                    )
                    if fname and str(fname).endswith(".log"):
                        effective_service = str(fname)[:-4]

                row = {
                    "org_id": org_id,
                    "timestamp": timestamp_str,
                    "service_name": effective_service,
                    "severity_number": severity_number,
                    "observed_timestamp": obs_timestamp_str,
                    "trace_id": trace_id,
                    "span_id": span_id,
                    "severity_text": severity_text,
                    "body": body_str,
                    "attributes": cleaned_attrs,
                    "resources": cleaned_res,
                }
                logs_rows.append(row)

    return logs_rows


def parse_otlp_metrics(data: bytes, org_id: str) -> List[Dict[str, Any]]:
    """
    Parses binary OTLP ExportMetricsServiceRequest protobuf, stamps authenticated org_id,
    and returns a list of dictionaries matching ClickHouse otel_metrics schema.
    """
    req = ExportMetricsServiceRequest()
    req.ParseFromString(data)

    metrics_rows = []
    for resource_metric in req.resource_metrics:
        res_attrs = extract_attributes(resource_metric.resource.attributes)
        service_name = res_attrs.get("service.name", "unknown-service")

        for scope_metric in resource_metric.scope_metrics:
            for metric in scope_metric.metrics:
                metric_name = metric.name
                
                # Check gauge or sum or summary
                data_type = metric.WhichOneof("data")
                data_points = []
                if data_type == "gauge":
                    data_points = metric.gauge.data_points
                elif data_type == "sum":
                    data_points = metric.sum.data_points
                
                for dp in data_points:
                    dp_val = dp.as_double if dp.WhichOneof("value") == "as_double" else float(dp.as_int)
                    ts_str = format_timestamp_ms(dp.time_unix_nano)

                    raw_attrs = {**res_attrs, **extract_attributes(dp.attributes)}
                    raw_attrs["org_id"] = org_id
                    cleaned_attrs = redact_and_truncate_attributes(raw_attrs)

                    row = {
                        "org_id": org_id,
                        "timestamp": ts_str,
                        "metric_name": metric_name,
                        "service_name": service_name,
                        "value": dp_val,
                        "attributes": cleaned_attrs,
                    }
                    metrics_rows.append(row)

    return metrics_rows
