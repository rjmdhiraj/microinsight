import logging
import re
import uuid
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any, Optional
import clickhouse_connect
from clickhouse_connect.driver.exceptions import DatabaseError

from app.config import settings
from app.schemas.services import ServiceItem, ServiceDetail, ServiceListResponse, ServiceStatus
from app.schemas.topology import (
    TopologyNode,
    TopologyEdge,
    NodeType,
    ServiceTopologyResponse,
)
from app.schemas.overview import OverviewSeriesResponse, OverviewTimeSeriesPoint
from app.schemas.telemetry import (
    LogItem,
    LogListResponse,
    SpanItem,
    TraceDetailResponse,
    MetricPoint,
    MetricSeries,
    MetricListResponse,
)

logger = logging.getLogger("microinsight.query.telemetry")

RE_TRACE_ID = re.compile(r"^[0-9a-fA-F]{32}$")


def classify_node_type(name: str) -> NodeType:
    lower = name.lower()
    if lower.startswith(("redis:", "memcached:")):
        return NodeType.cache
    if (
        lower.startswith((
            "postgresql:", "postgres:", "mysql:", "clickhouse:",
            "mongodb:", "cassandra:", "dynamodb:", "sqlite:"
        ))
        or ":" in name
    ):
        return NodeType.database
    if lower.startswith(("http://", "https://")) or "." in name or lower == "external-endpoint":
        return NodeType.external
    return NodeType.service


class TelemetryQueryService:
    """
    Query service executing analytical reads against ClickHouse ReplacingMergeTree tables:
    - Authenticates as microinsight_app (read-only)
    - Enforces strict org_id parameterization on EVERY query (zero cross-tenant leakage)
    - Applies 'FINAL' modifier for narrow windows (< 24h) to guarantee deduplicated data
    - Applies 'argMax(..., updated_at)' for broad multi-day ranges to avoid merge overhead
    """

    def __init__(self):
        self.host = settings.CLICKHOUSE_HOST
        self.port = settings.CLICKHOUSE_PORT
        self.user = settings.CLICKHOUSE_USER
        self.password = settings.CLICKHOUSE_PASSWORD
        self.database = settings.CLICKHOUSE_DB if settings.CLICKHOUSE_DB != "default" else "microinsight_telemetry"

    def _get_client(self, extra_settings: Optional[dict] = None) -> clickhouse_connect.driver.Client:
        query_settings = {
            "readonly": 1,
            "max_execution_time": 5,
            "max_memory_usage": 100_000_000,
            "max_rows_to_read": 1_000_000,
        }
        if extra_settings:
            query_settings.update(extra_settings)
        return clickhouse_connect.get_client(
            host=self.host,
            port=self.port,
            username=self.user,
            password=self.password,
            database=self.database,
            settings=query_settings,
        )

    def get_topology(
        self,
        org_id: str,
        window_start: Optional[datetime] = None,
        window_end: Optional[datetime] = None
    ) -> ServiceTopologyResponse:
        """
        Fetches directed service dependency topology with runtime edge rates.
        Uses FINAL on service_dependencies_windowed for exact deduplication.
        """
        now = datetime.now(timezone.utc)
        if window_end is None:
            window_end = now
        if window_start is None:
            window_start = window_end - timedelta(hours=1)

        duration_sec = max(1.0, (window_end - window_start).total_seconds())

        params = {
            "org_id": org_id,
            "start_time": window_start.strftime("%Y-%m-%d %H:%M:%S"),
            "end_time": window_end.strftime("%Y-%m-%d %H:%M:%S"),
        }

        sql = """
        SELECT
            caller_service,
            callee_service,
            sum(call_count) AS total_calls,
            sum(error_count) AS total_errors,
            quantilesTDigestMerge(0.5, 0.95, 0.99)(latency_tdigest) AS latencies
        FROM service_dependencies_windowed FINAL
        WHERE org_id = %(org_id)s
          AND window_start >= %(start_time)s
          AND window_start < %(end_time)s
          AND caller_service != ''
          AND callee_service != ''
        GROUP BY caller_service, callee_service;
        """

        client = self._get_client()
        try:
            result = client.query(sql, parameters=params)
        finally:
            client.close()

        edges: List[TopologyEdge] = []
        node_stats: Dict[str, Dict[str, Any]] = {}

        for row in result.result_rows:
            caller, callee, total_calls, total_errors, latencies = row
            total_calls = int(total_calls)
            total_errors = int(total_errors)
            p95_ms = float(latencies[1] / 1e6) if latencies and len(latencies) >= 2 else 0.0
            error_rate = float((total_errors / total_calls * 100.0) if total_calls > 0 else 0.0)
            rps = float(total_calls / duration_sec)

            edge_id = f"{caller}->{callee}"
            edges.append(TopologyEdge(
                id=edge_id,
                source=caller,
                target=callee,
                call_volume=total_calls,
                throughput_rps=round(rps, 2),
                error_rate=round(error_rate, 2),
                p95_latency_ms=round(p95_ms, 2),
                is_anomalous=(error_rate > 5.0),
            ))

            # Accumulate caller node stats
            if caller not in node_stats:
                node_stats[caller] = {"calls": 0, "errors": 0, "latencies": [], "is_target": False}

            # Accumulate callee node stats (traffic directed to callee)
            if callee not in node_stats:
                node_stats[callee] = {"calls": 0, "errors": 0, "latencies": [], "is_target": True}
            node_stats[callee]["calls"] += total_calls
            node_stats[callee]["errors"] += total_errors
            if p95_ms > 0:
                node_stats[callee]["latencies"].append(p95_ms)

        nodes: List[TopologyNode] = []
        for name, stats in node_stats.items():
            ntype = classify_node_type(name)
            is_inferred = (ntype != NodeType.service)
            calls = stats["calls"]
            errors = stats["errors"]
            err_rate = float((errors / calls * 100.0) if calls > 0 else 0.0)
            avg_p95 = float(sum(stats["latencies"]) / len(stats["latencies"])) if stats["latencies"] else 0.0
            rps = float(calls / duration_sec)

            if err_rate > 5.0:
                status = ServiceStatus.critical
            elif err_rate > 1.0:
                status = ServiceStatus.degraded
            else:
                status = ServiceStatus.healthy

            nodes.append(TopologyNode(
                id=name,
                name=name,
                type=ntype,
                status=status,
                environment="production",
                throughput_rps=round(rps, 2),
                error_rate=round(err_rate, 2),
                p95_latency_ms=round(avg_p95, 2),
                is_inferred=is_inferred,
            ))

        return ServiceTopologyResponse(
            nodes=nodes,
            edges=edges,
            window_start=window_start.isoformat(),
            window_end=window_end.isoformat(),
        )

    def get_services(
        self,
        org_id: str,
        window_start: Optional[datetime] = None,
        window_end: Optional[datetime] = None
    ) -> ServiceListResponse:
        """
        Lists services with current rolling error rates, p95 latencies, and throughput.
        Uses FINAL on service_metrics_1m for exact deduplication.
        """
        now = datetime.now(timezone.utc)
        if window_end is None:
            window_end = now
        if window_start is None:
            window_start = window_end - timedelta(hours=1)

        duration_sec = max(1.0, (window_end - window_start).total_seconds())

        params = {
            "org_id": org_id,
            "start_time": window_start.strftime("%Y-%m-%d %H:%M:%S"),
            "end_time": window_end.strftime("%Y-%m-%d %H:%M:%S"),
        }

        sql = """
        SELECT
            service_name,
            sum(request_count) AS total_requests,
            sum(error_count) AS total_errors,
            quantilesTDigestMerge(0.5, 0.95, 0.99)(latency_tdigest) AS latencies,
            min(window_start) AS first_window,
            max(window_start) AS last_window
        FROM service_metrics_1m FINAL
        WHERE org_id = %(org_id)s
          AND window_start >= %(start_time)s
          AND window_start < %(end_time)s
        GROUP BY service_name;
        """

        client = self._get_client()
        try:
            result = client.query(sql, parameters=params)
        finally:
            client.close()

        items: List[ServiceItem] = []
        for row in result.result_rows:
            svc_name, requests, errors, latencies, first_win, last_win = row
            requests = int(requests)
            errors = int(errors)
            err_rate = float((errors / requests * 100.0) if requests > 0 else 0.0)
            p95_ms = float(latencies[1] / 1e6) if latencies and len(latencies) >= 2 else 0.0
            rps = float(requests / duration_sec)

            if err_rate > 5.0:
                status = ServiceStatus.critical
            elif err_rate > 1.0:
                status = ServiceStatus.degraded
            else:
                status = ServiceStatus.healthy

            svc_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"{org_id}:{svc_name}"))
            items.append(ServiceItem(
                id=svc_id,
                name=svc_name,
                environment="production",
                status=status,
                error_rate=round(err_rate, 2),
                p95_latency_ms=round(p95_ms, 2),
                throughput_rps=round(rps, 2),
                instance_count=1,
                created_at=first_win.isoformat() if hasattr(first_win, "isoformat") else str(first_win),
                updated_at=last_win.isoformat() if hasattr(last_win, "isoformat") else str(last_win),
            ))

        return ServiceListResponse(services=items, total=len(items))

    def get_service_detail(
        self,
        org_id: str,
        service_id_or_name: str,
        window_start: Optional[datetime] = None,
        window_end: Optional[datetime] = None
    ) -> Optional[ServiceDetail]:
        """Fetches single service details, callers, and dependencies."""
        now = datetime.now(timezone.utc)
        if window_end is None:
            window_end = now
        if window_start is None:
            window_start = window_end - timedelta(hours=1)

        svc_list = self.get_services(org_id, window_start, window_end)
        matched_item = None
        for s in svc_list.services:
            if s.id == service_id_or_name or s.name == service_id_or_name:
                matched_item = s
                break

        if not matched_item:
            return None

        # Fetch dependencies (callees) and callers from service_dependencies_windowed
        params = {
            "org_id": org_id,
            "service_name": matched_item.name,
            "start_time": window_start.strftime("%Y-%m-%d %H:%M:%S"),
            "end_time": window_end.strftime("%Y-%m-%d %H:%M:%S"),
        }

        sql_deps = """
        SELECT DISTINCT callee_service
        FROM service_dependencies_windowed FINAL
        WHERE org_id = %(org_id)s
          AND caller_service = %(service_name)s
          AND window_start >= %(start_time)s
          AND window_start < %(end_time)s;
        """

        sql_callers = """
        SELECT DISTINCT caller_service
        FROM service_dependencies_windowed FINAL
        WHERE org_id = %(org_id)s
          AND callee_service = %(service_name)s
          AND window_start >= %(start_time)s
          AND window_start < %(end_time)s;
        """

        client = self._get_client()
        try:
            deps_res = client.query(sql_deps, parameters=params)
            callers_res = client.query(sql_callers, parameters=params)
        finally:
            client.close()

        deps = [r[0] for r in deps_res.result_rows]
        callers = [r[0] for r in callers_res.result_rows]

        return ServiceDetail(
            id=matched_item.id,
            name=matched_item.name,
            environment=matched_item.environment,
            status=matched_item.status,
            error_rate=matched_item.error_rate,
            p95_latency_ms=matched_item.p95_latency_ms,
            throughput_rps=matched_item.throughput_rps,
            instance_count=matched_item.instance_count,
            created_at=matched_item.created_at,
            updated_at=matched_item.updated_at,
            dependencies=deps,
            callers=callers,
        )

    def get_overview_series(
        self,
        org_id: str,
        time_range: str = "1h",
        step_seconds: int = 60,
        active_incidents_count: int = 0
    ) -> OverviewSeriesResponse:
        """
        Fetches high-level aggregated time-series metrics (RPS, error rate, p95 latency)
        using FINAL on service_metrics_1m.
        """
        now = datetime.now(timezone.utc)
        if time_range == "6h":
            delta = timedelta(hours=6)
            if step_seconds is None or step_seconds == 60:
                step_seconds = 300
        elif time_range == "24h":
            delta = timedelta(hours=24)
            if step_seconds is None or step_seconds == 60:
                step_seconds = 900
        elif time_range == "7d":
            delta = timedelta(days=7)
            if step_seconds is None or step_seconds == 60:
                step_seconds = 3600
        else:
            delta = timedelta(hours=1)
            if step_seconds is None:
                step_seconds = 60

        window_start = now - delta
        window_end = now

        params = {
            "org_id": org_id,
            "start_time": window_start.strftime("%Y-%m-%d %H:%M:%S"),
            "end_time": window_end.strftime("%Y-%m-%d %H:%M:%S"),
            "step_seconds": step_seconds,
        }

        sql = """
        SELECT
            toStartOfInterval(window_start, INTERVAL %(step_seconds)s SECOND) AS bucket,
            sum(request_count) AS total_requests,
            sum(error_count) AS total_errors,
            quantilesTDigestMerge(0.5, 0.95, 0.99)(latency_tdigest) AS latencies
        FROM service_metrics_1m FINAL
        WHERE org_id = %(org_id)s
          AND window_start >= %(start_time)s
          AND window_start < %(end_time)s
        GROUP BY bucket
        ORDER BY bucket ASC;
        """

        client = self._get_client()
        try:
            result = client.query(sql, parameters=params)
        finally:
            client.close()

        points: List[OverviewTimeSeriesPoint] = []
        for row in result.result_rows:
            bucket, reqs, errs, latencies = row
            reqs = int(reqs)
            errs = int(errs)
            err_rate = float((errs / reqs * 100.0) if reqs > 0 else 0.0)
            p95_ms = float(latencies[1] / 1e6) if latencies and len(latencies) >= 2 else 0.0
            rps = float(reqs / step_seconds)
            availability = float(max(0.0, 100.0 - err_rate))

            points.append(OverviewTimeSeriesPoint(
                timestamp=bucket.isoformat() if hasattr(bucket, "isoformat") else str(bucket),
                rps=round(rps, 2),
                error_rate=round(err_rate, 2),
                p95_latency_ms=round(p95_ms, 2),
                availability=round(availability, 2),
                active_incidents=active_incidents_count,
            ))

        return OverviewSeriesResponse(
            time_range=time_range,
            step_seconds=step_seconds,
            points=points,
        )

    def get_logs(
        self,
        org_id: str,
        service: Optional[str] = None,
        severity: Optional[str] = None,
        query: Optional[str] = None,
        trace_id: Optional[str] = None,
        time_range: str = "1h",
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        limit: int = 50,
        offset: int = 0,
    ) -> LogListResponse:
        now = datetime.now(timezone.utc)
        if end_time is None:
            end_time = now
        if start_time is None:
            delta = timedelta(days=7) if time_range == "7d" else (
                timedelta(hours=24) if time_range == "24h" else (
                    timedelta(hours=6) if time_range == "6h" else timedelta(hours=1)
                )
            )
            start_time = end_time - delta

        if (end_time - start_time) > timedelta(days=30):
            raise ValueError("Requested time range exceeds 30-day limit")

        limit = min(500, max(1, limit))
        offset = max(0, offset)

        params: Dict[str, Any] = {
            "org_id": org_id,
            "start_time": start_time.strftime("%Y-%m-%d %H:%M:%S"),
            "end_time": end_time.strftime("%Y-%m-%d %H:%M:%S"),
            "limit": limit,
            "offset": offset,
        }

        where_clauses = [
            "org_id = %(org_id)s",
            "timestamp >= %(start_time)s",
            "timestamp <= %(end_time)s",
        ]

        if service:
            where_clauses.append("service_name = %(service)s")
            params["service"] = service

        if severity:
            where_clauses.append("severity_text = %(severity)s")
            params["severity"] = severity.upper()

        if trace_id:
            if not RE_TRACE_ID.match(trace_id):
                raise ValueError("Invalid trace_id: must be 32 hexadecimal characters")
            where_clauses.append("trace_id = %(trace_id)s")
            params["trace_id"] = trace_id

        if query:
            where_clauses.append("positionCaseInsensitive(body, %(query)s) > 0")
            params["query"] = query

        sql_where = " AND ".join(where_clauses)

        sql = f"""
        SELECT
            toString(timestamp) AS ts,
            service_name,
            severity_number,
            severity_text,
            body,
            trace_id,
            span_id,
            attributes,
            resources
        FROM otel_logs
        WHERE {sql_where}
        ORDER BY timestamp DESC
        LIMIT %(limit)s OFFSET %(offset)s;
        """

        client = self._get_client()
        try:
            result = client.query(sql, parameters=params)
        finally:
            client.close()

        logs: List[LogItem] = []
        for row in result.result_rows:
            ts, svc, sev_num, sev_txt, body, tid, sid, attrs, res = row
            logs.append(LogItem(
                timestamp=str(ts),
                service_name=svc,
                severity_number=int(sev_num),
                severity_text=sev_txt,
                body=body,
                trace_id=tid if tid else None,
                span_id=sid if sid else None,
                attributes=dict(attrs) if attrs else {},
                resources=dict(res) if res else {},
            ))

        next_cursor = str(offset + limit) if len(logs) == limit else None
        return LogListResponse(
            logs=logs,
            total=len(logs),
            next_cursor=next_cursor,
        )

    def get_trace_tree(
        self,
        org_id: str,
        trace_id: str,
        time_range: str = "7d",
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
    ) -> TraceDetailResponse:
        if not RE_TRACE_ID.match(trace_id):
            raise ValueError("Invalid trace_id: must be 32 hexadecimal characters")

        now = datetime.now(timezone.utc)
        if end_time is None:
            end_time = now
        if start_time is None:
            delta = timedelta(days=7) if time_range == "7d" else (
                timedelta(days=30) if time_range == "30d" else timedelta(hours=24)
            )
            start_time = end_time - delta

        if (end_time - start_time) > timedelta(days=30):
            raise ValueError("Requested time range exceeds 30-day limit")

        params: Dict[str, Any] = {
            "org_id": org_id,
            "trace_id": trace_id,
            "start_time": start_time.strftime("%Y-%m-%d %H:%M:%S"),
            "end_time": end_time.strftime("%Y-%m-%d %H:%M:%S"),
        }

        sql = """
        SELECT
            span_id,
            parent_span_id,
            service_name,
            span_name,
            span_kind,
            status_code,
            status_message,
            duration_ns,
            toString(start_time) AS st,
            toString(end_time) AS et,
            attributes,
            events.name,
            events.timestamp,
            events.attributes
        FROM otel_spans
        WHERE org_id = %(org_id)s
          AND trace_id = %(trace_id)s
          AND start_time >= %(start_time)s
          AND start_time <= %(end_time)s
        ORDER BY start_time ASC;
        """

        client = self._get_client()
        try:
            result = client.query(sql, parameters=params)
        finally:
            client.close()

        if not result.result_rows:
            return TraceDetailResponse(
                trace_id=trace_id,
                root_service="unknown",
                duration_ms=0.0,
                start_time="",
                end_time="",
                span_count=0,
                spans=[],
            )

        raw_spans: List[SpanItem] = []
        span_map: Dict[str, SpanItem] = {}

        for row in result.result_rows:
            sid, pid, svc, sname, skind, scode, smsg, dur_ns, st, et, attrs, ev_names, ev_times, ev_attrs = row
            dur_ns = int(dur_ns)
            dur_ms = round(dur_ns / 1e6, 3)

            events_list = []
            if ev_names and len(ev_names) > 0:
                for idx in range(len(ev_names)):
                    events_list.append({
                        "name": ev_names[idx] if idx < len(ev_names) else "",
                        "timestamp": str(ev_times[idx]) if idx < len(ev_times) else "",
                        "attributes": dict(ev_attrs[idx]) if idx < len(ev_attrs) else {},
                    })

            span_item = SpanItem(
                span_id=sid,
                parent_span_id=pid if pid else None,
                service_name=svc,
                span_name=sname,
                span_kind=skind,
                status_code=scode,
                status_message=smsg or "",
                duration_ns=dur_ns,
                duration_ms=dur_ms,
                start_time=str(st),
                end_time=str(et),
                attributes=dict(attrs) if attrs else {},
                events=events_list,
                children=[],
            )
            raw_spans.append(span_item)
            span_map[sid] = span_item

        # Assemble tree hierarchy
        root_spans: List[SpanItem] = []
        for s in raw_spans:
            if s.parent_span_id and s.parent_span_id in span_map:
                span_map[s.parent_span_id].children.append(s)
            else:
                root_spans.append(s)

        first_span = raw_spans[0]
        last_span = raw_spans[-1]
        root_service = root_spans[0].service_name if root_spans else first_span.service_name
        total_duration_ms = max(s.duration_ms for s in raw_spans)

        return TraceDetailResponse(
            trace_id=trace_id,
            root_service=root_service,
            duration_ms=total_duration_ms,
            start_time=first_span.start_time,
            end_time=last_span.end_time,
            span_count=len(raw_spans),
            spans=root_spans if root_spans else raw_spans,
        )

    def get_metrics(
        self,
        org_id: str,
        service: Optional[str] = None,
        metric_name: Optional[str] = None,
        time_range: str = "1h",
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        step_seconds: Optional[int] = None,
    ) -> MetricListResponse:
        now = datetime.now(timezone.utc)
        if end_time is None:
            end_time = now
        if start_time is None:
            delta = timedelta(days=7) if time_range == "7d" else (
                timedelta(hours=24) if time_range == "24h" else (
                    timedelta(hours=6) if time_range == "6h" else timedelta(hours=1)
                )
            )
            start_time = end_time - delta

        if (end_time - start_time) > timedelta(days=30):
            raise ValueError("Requested time range exceeds 30-day limit")

        if step_seconds is None:
            step_seconds = 3600 if time_range == "7d" else (
                900 if time_range == "24h" else (300 if time_range == "6h" else 60)
            )

        params: Dict[str, Any] = {
            "org_id": org_id,
            "start_time": start_time.strftime("%Y-%m-%d %H:%M:%S"),
            "end_time": end_time.strftime("%Y-%m-%d %H:%M:%S"),
            "step_seconds": step_seconds,
        }

        where_clauses = [
            "org_id = %(org_id)s",
            "timestamp >= %(start_time)s",
            "timestamp <= %(end_time)s",
        ]

        if service:
            where_clauses.append("service_name = %(service)s")
            params["service"] = service

        if metric_name:
            where_clauses.append("metric_name = %(metric_name)s")
            params["metric_name"] = metric_name

        sql_where = " AND ".join(where_clauses)

        sql = f"""
        SELECT
            toStartOfInterval(timestamp, INTERVAL %(step_seconds)s SECOND) AS bucket,
            service_name,
            metric_name,
            avg(value) AS avg_value
        FROM otel_metrics
        WHERE {sql_where}
        GROUP BY bucket, service_name, metric_name
        ORDER BY bucket ASC;
        """

        client = self._get_client()
        try:
            result = client.query(sql, parameters=params)
        finally:
            client.close()

        series_map: Dict[tuple, List[MetricPoint]] = {}
        for row in result.result_rows:
            bucket, svc, mname, val = row
            key = (str(svc), str(mname))
            if key not in series_map:
                series_map[key] = []
            series_map[key].append(MetricPoint(
                timestamp=bucket.isoformat() if hasattr(bucket, "isoformat") else str(bucket),
                value=round(float(val), 4),
            ))

        metrics_list: List[MetricSeries] = []
        for (svc, mname), points in series_map.items():
            unit = "percent" if "utilization" in mname else ("bytes" if "memory" in mname else None)
            metrics_list.append(MetricSeries(
                service_name=svc,
                metric_name=mname,
                unit=unit,
                points=points,
            ))

        return MetricListResponse(
            time_range=time_range,
            metrics=metrics_list,
        )


telemetry_query_service = TelemetryQueryService()
