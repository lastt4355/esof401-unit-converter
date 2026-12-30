"""Exercise the real Flask handlers without requiring Docker or a live port."""

import json

import pytest
from prometheus_client.parser import text_string_to_metric_families

import app as api

VALID = "/convert?value=5&from_unit=km&to_unit=m"


@pytest.fixture
def client():
    return api.create_app().test_client()


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.is_json and response.json == {"status": "ok"}
    assert response.headers["X-Request-ID"]


@pytest.mark.parametrize(
    ("value", "source", "target", "expected"),
    [
        ("5", "km", "m", 5000),
        ("0.5", "M", "cm", 50),
        ("-2", "ft", "in", -24),
        ("1", "mi", "km", 1.609344),
        ("2e3", "g", "kg", 2),
        ("1", "lb", "oz", 16),
        ("0", "C", "f", 32),
        ("32", "f", "c", 0),
        ("273.15", "k", "C", 0),
        ("-459.67", "f", "k", 0),
        ("37", "c", "c", 37),
        ("-40", "c", "f", -40),
        ("100", "c", "k", 373.15),
    ],
)
def test_conversions(client, value, source, target, expected):
    response = client.get(
        "/convert",
        query_string={
            "value": value,
            "from_unit": source,
            "to_unit": target,
        },
    )
    assert response.status_code == 200
    assert response.json == {"result": pytest.approx(expected), "unit": target.lower()}


@pytest.mark.parametrize(
    "query",
    [
        "",
        "value=1",
        "value=3&from_unit=km",
        "value=1&from_unit=m&to_unit=kg",
        "value=2&from_unit=banana&to_unit=m",
        "value=1&from_unit=m&to_unit=m&extra=1",
        "value=1&value=2&from_unit=m&to_unit=km",
        "value=-0.01&from_unit=k&to_unit=f",
        "value=-274&from_unit=c&to_unit=c",
        "value=-460&from_unit=f&to_unit=c",
        *[
            f"value={v}&from_unit=m&to_unit=ft"
            for v in ("", "NaN", "inf", "0x1", "hello", "1e999", "1e-999", "1e13", "9" * 65)
        ],
    ],
)
def test_bad_input_is_a_client_error(client, query):
    response = client.get("/convert?" + query)
    assert response.status_code == 400
    assert response.json["error"]


def test_http_errors_and_allow_header(client):
    response = client.post("/convert")
    assert response.status_code == 405
    assert "GET" in response.headers["Allow"]
    assert response.is_json
    assert client.get("/unknown").status_code == 404


def test_fault_switch_is_off_by_default(client):
    assert client.get(VALID, headers={"X-Demo-Error": "1"}).status_code == 200


def test_unexpected_error_is_sanitized(client, monkeypatch):
    def broken(*args):
        raise RuntimeError("unpublished exception details")

    monkeypatch.setattr(api, "convert", broken)
    response = client.get(VALID)
    assert response.status_code == 500
    assert response.json == {
        "error": "Internal server error",
        "request_id": response.headers["X-Request-ID"],
    }


def test_log_levels_and_request_ids(caplog, monkeypatch):
    monkeypatch.setattr(api.log, "handlers", [caplog.handler])
    client = api.create_app(demo_errors=True).test_client()
    responses = [
        client.get(VALID),
        client.get("/convert?private=redact-this"),
        client.get(VALID, headers={"X-Demo-Error": "1"}),
    ]
    events = [json.loads(r.message) for r in caplog.records if r.name == api.log.name]
    assert [event["level"] for event in events] == ["INFO", "WARNING", "ERROR"]
    assert [event["status"] for event in events] == [200, 400, 500]
    assert events[2]["error_type"] == "RuntimeError"
    assert "redact-this" not in json.dumps(events)
    for event, response in zip(events, responses, strict=True):
        assert event["request_id"] == response.headers["X-Request-ID"]
        assert event["duration_ms"] >= 0


def test_prometheus_samples_exclude_scrapes(client):
    client.get(VALID)
    client.get("/convert")
    client.get("/unknown/user-supplied-label")
    client.get("/metrics")
    response = client.get("/metrics")
    assert response.status_code == 200 and response.mimetype == "text/plain"
    text = response.get_data(as_text=True)
    assert "user-supplied-label" not in text
    samples = [s for f in text_string_to_metric_families(text) for s in f.samples]
    counts = {
        (s.labels["route"], s.labels["status"]): s.value
        for s in samples
        if s.name == "converter_requests_total"
    }
    assert counts == {
        ("/convert", "200"): 1,
        ("/convert", "400"): 1,
        ("/convert", "500"): 0,
        ("unmatched", "404"): 1,
    }
    assert any(
        s.name == "converter_request_duration_seconds_count"
        and s.labels["route"] == "/convert"
        and s.value == 2
        for s in samples
    )
    assert any(s.name == "converter_request_duration_seconds_bucket" for s in samples)
