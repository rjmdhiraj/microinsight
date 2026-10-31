import logging
from datetime import datetime
from typing import Dict, Any
import clickhouse_connect

logger = logging.getLogger("ai_engine.rollup")


POPULATE_SERVICE_METRICS_SQL = """
INSERT INTO service_metrics_1m
SELECT
    org_id,
    toStartOfMinute(start_time) AS window_start,
    service_name,
    count() AS request_count,
    countIf(status_code = 'ERROR') AS error_count,
    quantilesTDigestState(0.5, 0.95, 0.99)(duration_ns) AS latency_tdigest,
    now() AS updated_at
FROM otel_spans
WHERE start_time >= %(window_start)s
  AND start_time < %(window_end)s
  AND span_kind = 'SERVER'
GROUP BY org_id, window_start, service_name;
"""

POPULATE_SERVICE_DEPENDENCIES_SQL = """
INSERT INTO service_dependencies_windowed
SELECT
    s.org_id,
    toStartOfMinute(s.start_time) AS window_start,
    c.service_name AS caller_service,
    s.service_name AS callee_service,
    count() AS call_count,
    countIf(s.status_code = 'ERROR') AS error_count,
    quantilesTDigestState(0.5, 0.95, 0.99)(s.duration_ns) AS latency_tdigest,
    now() AS updated_at
FROM otel_spans AS s
JOIN otel_spans AS c
  ON s.org_id = c.org_id
 AND s.trace_id = c.trace_id
 AND s.parent_span_id = c.span_id
WHERE s.start_time >= %(window_start)s
  AND s.start_time < %(window_end)s
  AND c.start_time >= %(window_start)s - INTERVAL 10 SECOND
  AND c.start_time < %(window_end)s
  AND s.span_kind = 'SERVER'
  AND c.span_kind = 'CLIENT'
  AND c.service_name != ''
  AND s.service_name != ''
GROUP BY s.org_id, window_start, caller_service, callee_service

UNION ALL

-- Inferred callee calls (DB, Cache, External) lacking downstream server spans
SELECT
    c.org_id,
    toStartOfMinute(c.start_time) AS window_start,
    c.service_name AS caller_service,
    multiIf(
        mapContains(c.attributes, 'db.system.name') AND c.attributes['db.system.name'] != '',
        concat(c.attributes['db.system.name'], ':', if(mapContains(c.attributes, 'db.namespace') AND c.attributes['db.namespace'] != '', c.attributes['db.namespace'], 'default')),
        mapContains(c.attributes, 'db.system') AND c.attributes['db.system'] != '',
        concat(c.attributes['db.system'], ':', if(mapContains(c.attributes, 'db.name') AND c.attributes['db.name'] != '', c.attributes['db.name'], 'default')),
        mapContains(c.attributes, 'peer.service') AND c.attributes['peer.service'] != '',
        c.attributes['peer.service'],
        mapContains(c.attributes, 'server.address') AND c.attributes['server.address'] != '',
        c.attributes['server.address'],
        mapContains(c.attributes, 'net.peer.name') AND c.attributes['net.peer.name'] != '',
        c.attributes['net.peer.name'],
        mapContains(c.attributes, 'url.full') AND domain(c.attributes['url.full']) != '',
        domain(c.attributes['url.full']),
        mapContains(c.attributes, 'http.url') AND domain(c.attributes['http.url']) != '',
        domain(c.attributes['http.url']),
        'external-endpoint'
    ) AS callee_service,
    count() AS call_count,
    countIf(c.status_code = 'ERROR') AS error_count,
    quantilesTDigestState(0.5, 0.95, 0.99)(c.duration_ns) AS latency_tdigest,
    now() AS updated_at
FROM otel_spans AS c
LEFT ANTI JOIN (
    SELECT org_id, trace_id, parent_span_id
    FROM otel_spans
    WHERE start_time >= %(window_start)s - INTERVAL 10 SECOND
      AND start_time < %(window_end)s + INTERVAL 10 SECOND
      AND span_kind = 'SERVER'
) AS s ON c.org_id = s.org_id AND c.trace_id = s.trace_id AND c.span_id = s.parent_span_id
WHERE c.start_time >= %(window_start)s
  AND c.start_time < %(window_end)s
  AND c.span_kind = 'CLIENT'
  AND c.service_name != ''
  AND (
      mapContains(c.attributes, 'db.system') OR
      mapContains(c.attributes, 'db.system.name') OR
      mapContains(c.attributes, 'peer.service') OR
      mapContains(c.attributes, 'server.address') OR
      mapContains(c.attributes, 'net.peer.name') OR
      mapContains(c.attributes, 'http.url') OR
      mapContains(c.attributes, 'url.full')
  )
GROUP BY c.org_id, window_start, caller_service, callee_service
HAVING callee_service != '';
"""


def recompute_window(
    client: clickhouse_connect.driver.Client,
    window_start: datetime,
    window_end: datetime
) -> Dict[str, Any]:
    """
    Executes idempotent whole-minute window recomputations:
    1. Aggregates SERVER spans into service_metrics_1m ReplacingMergeTree.
    2. Joins SERVER to CLIENT spans (on org_id, trace_id, parent_span_id=span_id).
    3. Infers uninstrumented database/cache/external nodes from CLIENT spans via multiIf
       while strictly excluding instrumented child server spans via LEFT ANTI JOIN.
    4. Writes into service_dependencies_windowed ReplacingMergeTree.
    """
    params = {
        "window_start": window_start.strftime("%Y-%m-%d %H:%M:%S"),
        "window_end": window_end.strftime("%Y-%m-%d %H:%M:%S"),
    }
    logger.info(f"Recomputing window from {params['window_start']} to {params['window_end']}")

    # 1. Rollup service_metrics_1m
    client.command(POPULATE_SERVICE_METRICS_SQL, parameters=params)

    # 2. Rollup service_dependencies_windowed
    client.command(POPULATE_SERVICE_DEPENDENCIES_SQL, parameters=params)

    return {"status": "ok", "window_start": params["window_start"], "window_end": params["window_end"]}
