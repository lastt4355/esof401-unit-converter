"""Flask app with per-process Prometheus metrics and JSON request logs."""

import json
import logging
import os
import sys
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from flask import Flask, Response, g, request
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
)
from werkzeug.exceptions import HTTPException

from converter import InvalidConversion, convert

log = logging.getLogger("converter.requests")
if not log.handlers:
    log.addHandler(logging.StreamHandler(sys.stdout))
log.setLevel(logging.INFO)
log.propagate = False


def create_app(*, demo_errors: bool = False) -> Flask:
    app = Flask(__name__, static_folder=None)
    registry = CollectorRegistry()
    requests = Counter(
        "converter_requests_total",
        "HTTP responses excluding metrics scrapes.",
        ["route", "status"],
        registry=registry,
    )
    latency = Histogram(
        "converter_request_duration_seconds",
        "Server time before sending the response.",
        ["route"],
        registry=registry,
        buckets=(
            0.00005,
            0.0001,
            0.00025,
            0.0005,
            0.001,
            0.0025,
            0.005,
            0.01,
            0.025,
            0.05,
            0.1,
            0.25,
            0.5,
            1,
            2.5,
            5,
            10,
        ),
    )
    # Expose a zero baseline so the first conversions appear on the dashboard.
    for code in ("200", "400", "500"):
        requests.labels("/convert", code)
    latency.labels("/convert")

    @app.before_request
    def start_timer():
        g.started = perf_counter()
        g.request_id = uuid4().hex

    @app.after_request
    def observe(response):
        elapsed = perf_counter() - g.started
        # Use route templates, never arbitrary URLs or user-provided metric labels.
        route = request.url_rule.rule if request.url_rule else "unmatched"
        status = response.status_code
        response.headers["X-Request-ID"] = g.request_id
        if route != "/metrics":
            requests.labels(route, str(status)).inc()
            latency.labels(route).observe(elapsed)
        level = (
            logging.ERROR if status >= 500 else logging.WARNING if status >= 400 else logging.INFO
        )
        event = {
            "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "level": logging.getLevelName(level),
            "event": "http_request",
            "method": request.method,
            "route": route,
            "status": status,
            "duration_ms": round(elapsed * 1000, 4),
            "request_id": g.request_id,
        }
        if hasattr(g, "error_type"):
            event["error_type"] = g.error_type
        log.log(level, json.dumps(event, separators=(",", ":")))
        return response

    @app.errorhandler(InvalidConversion)
    def invalid(error):
        g.error_type = "invalid_conversion"
        return {"error": str(error)}, 400

    @app.errorhandler(HTTPException)
    def http_error(error):
        response = error.get_response()  # Preserve headers such as Allow on 405.
        response.data = app.json.dumps({"error": error.name})
        response.content_type = "application/json"
        return response

    @app.errorhandler(Exception)
    def unexpected(error):
        g.error_type = type(error).__name__
        return {"error": "Internal server error", "request_id": g.request_id}, 500

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/convert")
    def conversion():
        fields = ("value", "from_unit", "to_unit")
        args = request.args
        if set(args) != set(fields) or any(len(args.getlist(k)) != 1 for k in fields):
            raise InvalidConversion("Supply value, from_unit and to_unit exactly once.")
        source = args["from_unit"].strip().lower()
        target = args["to_unit"].strip().lower()
        if demo_errors and request.headers.get("X-Demo-Error") == "1":
            raise RuntimeError("Explicit local demonstration")
        result = convert(args["value"].strip(), source, target)
        return {"result": result, "unit": target}

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(registry), content_type=CONTENT_TYPE_LATEST)

    return app


app = create_app(demo_errors=os.getenv("ENABLE_DEMO_ERRORS") == "1")
