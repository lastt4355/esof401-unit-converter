"""Send local demo traffic and check real samples in Prometheus and Grafana."""

import argparse
import json
import math
import sys
import time
from collections import Counter
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

API = "http://127.0.0.1:8000"
PROM = "http://127.0.0.1:9090/api/v1"
GRAFANA = "http://127.0.0.1:3000/api"
DASHBOARD = "/dashboards/uid/unit-converter"
COUNT = 'sum by (status) (converter_requests_total{job="converter",route="/convert"})'


def check(condition, message):
    if not condition:
        raise ValueError(message)


def fetch(url, *, expected=200, fault=False, data=None):
    headers = {"X-Demo-Error": "1"} if fault else {}
    body = None
    if data is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(data).encode()
    try:
        response = urlopen(Request(url, data=body, headers=headers), timeout=15)
    except HTTPError as error:
        response = error
    with response:
        text = response.read().decode()
        hint = " Start Compose with ENABLE_DEMO_ERRORS=1." if fault else ""
        check(
            response.status == expected,
            f"{url} returned {response.status}, expected {expected}.{hint} {text[:160]}",
        )
        if url == API + "/metrics":
            return text
        result = json.loads(text)
        if fault:
            check(
                response.headers.get("X-Request-ID") == result.get("request_id"),
                "The error response and log correlation IDs differ.",
            )
        return result


def eventually(label, operation, timeout=75):
    deadline = time.monotonic() + timeout
    while True:
        try:
            return operation()
        except (OSError, ValueError, KeyError, IndexError) as error:
            if time.monotonic() >= deadline:
                raise ValueError(f"{label} timed out. Last observation was {error}") from error
            time.sleep(2)


def query(expr):
    result = fetch(PROM + "/query?" + urlencode({"query": expr}))
    check(result["status"] == "success", "Prometheus rejected the query.")
    return result["data"]["result"]


def counts():
    result = {row["metric"]["status"]: int(float(row["value"][1])) for row in query(COUNT)}
    check({"200", "400", "500"} <= result.keys(), f"Waiting for counter baseline, got {result}")
    return result


def ready():
    rows = query('up{job="converter"}')
    check(len(rows) == 1 and float(rows[0]["value"][1]) == 1, "Check Prometheus Targets.")
    return counts()


def generate(rounds, faults):
    cases = [
        (5, "km", "m", 200, 5000),
        (32, "f", "c", 200, 0),
        (2.5, "kg", "g", 200, 2500),
        ("bad", "m", "km", 400, None),
        (1, "m", "kg", 400, None),
    ]
    if faults:
        cases.append((1, "km", "m", 500, None))
    sent = Counter()
    for r in range(rounds):
        for value, source, target, status, result in cases:
            args = urlencode({"value": value, "from_unit": source, "to_unit": target})
            response = fetch(API + "/convert?" + args, expected=status, fault=status == 500)
            if status == 200:
                check(
                    response == {"result": result, "unit": target}, f"Wrong conversion {response}"
                )
            else:
                check(bool(response.get("error")), "Missing JSON error message.")
            sent[str(status)] += 1
        if r + 1 < rounds:
            time.sleep(1)
    return dict(sent)


def verify_panels(baseline, sent, direct):
    dashboard = fetch(GRAFANA + DASHBOARD)["dashboard"]
    panels = {p["id"]: p for p in dashboard["panels"]}
    check(set(panels) == {1, 2}, "The two dashboard panels are not provisioned.")
    count_expr, latency_expr = (panels[n]["targets"][0]["expr"] for n in (1, 2))
    check(count_expr == COUNT, "The dashboard counter query changed.")
    after = counts()
    delta = {key: after[key] - baseline[key] for key in sent}
    check(all(delta[key] >= sent[key] for key in sent), f"Observed changes {delta}, sent {sent}")
    latency = float(query(latency_expr)[0]["value"][1])
    check(math.isfinite(latency) and latency > 0, f"No recent latency samples ({latency}).")
    if not direct:
        for panel in panels.values():
            source = panel["datasource"]
            check(source["uid"] == "converter-prometheus", "Unexpected dashboard data source.")
            proxied = fetch(
                GRAFANA
                + "/datasources/proxy/uid/"
                + source["uid"]
                + "/api/v1/query?"
                + urlencode({"query": panel["targets"][0]["expr"]})
            )
            rows = proxied["data"]["result"]
            check(
                rows and all(math.isfinite(float(row["value"][1])) for row in rows),
                f"Grafana did not return numeric data for panel {panel['id']}.",
            )
    return delta, latency


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo-errors", action="store_true", help="Also request a controlled 500.")
    parser.add_argument(
        "--rounds", type=int, default=5, help="Repeat each traffic pattern 1–60 times."
    )
    parser.add_argument(
        "--direct",
        action="store_true",
        help="Diagnose Prometheus directly. Skip the Grafana proxy check.",
    )
    args = parser.parse_args()
    if not 1 <= args.rounds <= 60:
        parser.error("--rounds must be between 1 and 60")
    check(fetch(API + "/health") == {"status": "ok"}, "Unexpected health response.")
    check(
        "converter_request_duration_seconds_bucket" in fetch(API + "/metrics"),
        "Missing histogram on /metrics.",
    )
    print("PASS  /health returned 200 and /metrics exposed a histogram.", flush=True)
    baseline = eventually("Prometheus scrape", ready)
    print(f"PASS  Converter target is UP. Initial counts {baseline}", flush=True)
    sent = generate(args.rounds, args.demo_errors)
    print(f"PASS  Validated HTTP responses {sent}", flush=True)
    delta, latency = eventually(
        "Dashboard queries", lambda: verify_panels(baseline, sent, args.direct)
    )
    print(f"PASS  Counter changes {delta}. Estimated p95 latency {latency:.4f} ms.")
    if args.direct:
        print("DIRECT  Both provisioned queries ran in Prometheus. Grafana proxy was skipped.")
    else:
        print("PASS  Both provisioned panels returned data through Grafana.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, IndexError, URLError) as exc:
        sys.exit(f"FAIL  {exc}")
