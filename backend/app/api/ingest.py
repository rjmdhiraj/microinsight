from fastapi import APIRouter, Request, Response
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceResponse
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceResponse
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceResponse

from app.ingest.auth import authenticate_ingest_request
from app.ingest.payload import read_and_decompress_payload
from app.ingest.parser import parse_otlp_traces, parse_otlp_logs, parse_otlp_metrics
from app.ingest.buffer import ingest_buffer

router = APIRouter(tags=["Telemetry Ingestion"])


@router.post(
    "/v1/traces",
    summary="OTLP/HTTP traces ingestion endpoint",
    response_class=Response,
    responses={
        200: {"content": {"application/x-protobuf": {}}},
        401: {"description": "Invalid or missing API key"},
        413: {"description": "Payload exceeds 5 MB compressed or 20 MB decompressed limit"},
        429: {"description": "Rate limit exceeded or ingestion buffer backpressure active"}
    }
)
async def ingest_traces(request: Request):
    """
    Ingests OTLP protobuf traces with server-side org_id stamping and redaction.
    """
    tenant = await authenticate_ingest_request(request)
    raw_payload = await read_and_decompress_payload(request)
    spans = parse_otlp_traces(raw_payload, tenant.org_id)
    await ingest_buffer.add_spans(spans)

    resp_proto = ExportTraceServiceResponse()
    return Response(
        content=resp_proto.SerializeToString(),
        media_type="application/x-protobuf",
        status_code=200
    )


@router.post(
    "/v1/logs",
    summary="OTLP/HTTP logs ingestion endpoint",
    response_class=Response,
    responses={
        200: {"content": {"application/x-protobuf": {}}},
        401: {"description": "Invalid or missing API key"},
        413: {"description": "Payload exceeds 5 MB compressed or 20 MB decompressed limit"},
        429: {"description": "Rate limit exceeded or ingestion buffer backpressure active"}
    }
)
async def ingest_logs(request: Request):
    """
    Ingests OTLP protobuf logs with server-side org_id stamping and redaction.
    """
    tenant = await authenticate_ingest_request(request)
    raw_payload = await read_and_decompress_payload(request)
    logs = parse_otlp_logs(raw_payload, tenant.org_id)
    await ingest_buffer.add_logs(logs)

    resp_proto = ExportLogsServiceResponse()
    return Response(
        content=resp_proto.SerializeToString(),
        media_type="application/x-protobuf",
        status_code=200
    )


@router.post(
    "/v1/metrics",
    summary="OTLP/HTTP metrics ingestion endpoint",
    response_class=Response,
    responses={
        200: {"content": {"application/x-protobuf": {}}},
        401: {"description": "Invalid or missing API key"},
        413: {"description": "Payload exceeds 5 MB compressed or 20 MB decompressed limit"},
        429: {"description": "Rate limit exceeded or ingestion buffer backpressure active"}
    }
)
async def ingest_metrics(request: Request):
    """
    Ingests OTLP protobuf resource metrics with server-side org_id stamping and redaction.
    """
    tenant = await authenticate_ingest_request(request)
    raw_payload = await read_and_decompress_payload(request)
    metrics = parse_otlp_metrics(raw_payload, tenant.org_id)
    await ingest_buffer.add_metrics(metrics)

    resp_proto = ExportMetricsServiceResponse()
    return Response(
        content=resp_proto.SerializeToString(),
        media_type="application/x-protobuf",
        status_code=200
    )
