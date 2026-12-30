# Unit converter API

A small Flask service for ESOF401 Software Deployment and Maintenance. The demonstration follows a conversion from the HTTP response to a JSON request log, a Prometheus sample and two Grafana charts.

## Run the complete demonstration

Use a terminal in this directory with Docker Desktop or Docker Engine, Docker Compose v2.20 or later, and Python 3.12. Start Docker first. The initial build downloads the Python, Prometheus and Grafana images. Ports 8000, 9090 and 3000 must be free.

```bash
bash scripts/demo.sh
```

The script checks the Compose file, starts the three services, waits for their health checks and sends 30 conversion requests. It checks the replies, reads the counters before and after the run, and asks Grafana for both dashboard queries. The script uses the Python standard library, so this path needs no local package installation.

| Open on this computer | What to check |
| --- | --- |
| [Health](http://127.0.0.1:8000/health) | HTTP 200 and `{"status":"ok"}` |
| [Example conversion](http://127.0.0.1:8000/convert?value=5&from_unit=km&to_unit=m) | The result is 5,000 metres. |
| [Raw metrics](http://127.0.0.1:8000/metrics) | Counter samples and histogram buckets appear as text. |
| [Prometheus targets](http://127.0.0.1:9090/targets) | The `converter` job is UP and scrapes `api:8000/metrics` every five seconds. |
| [Grafana dashboard](http://127.0.0.1:3000/d/unit-converter/unit-converter) | Request totals by status and estimated p95 latency in milliseconds. |

The demo enables a controlled failure for this local exercise. Only conversions with the extra header `X-Demo-Error: 1` take that path. Keep the services on loopback. Stop the exercise after recording your results.

```bash
docker compose logs --no-color --tail 50 api
docker compose down
```

For everyday use, start with the default settings. The error header is ignored. The following check sends 15 valid and 10 invalid conversions.

```bash
docker compose up -d --build --wait
docker compose ps
curl -i http://127.0.0.1:8000/health
python3 scripts/verify.py
```

## API contract

All three endpoints accept GET. The only conversion parameters are `value`, `from_unit` and `to_unit`. Supply each once. Unit names are case-insensitive and the returned symbol is lowercase.

| Measurement | Accepted symbols | Conversion rule |
| --- | --- | --- |
| Length | `mm cm m km in ft yd mi` | Scale through metres. |
| Mass | `g kg oz lb` | Scale through grams. |
| Temperature | `c f k` | Apply offsets and scales through Celsius. Reject values below absolute zero. |

The input accepts decimal or scientific notation, with a maximum of 64 characters and an absolute value up to 10¹². Use a URL-encoded plus sign (`%2B`) for an explicit positive exponent. Results use floating-point arithmetic and normally round to 12 significant digits. This is a teaching example for ordinary measurements.

```bash
curl -i 'http://127.0.0.1:8000/convert?value=5&from_unit=km&to_unit=m'
curl -i 'http://127.0.0.1:8000/convert?value=1&from_unit=m&to_unit=kg'
```

The first response is HTTP 200 with `{"result":5000.0,"unit":"m"}`. The second is HTTP 400 with a JSON error explaining that both units must belong to the same group. Unknown routes return 404. Unsupported methods such as POST on the conversion route return 405.

## Run Python and the tests without Docker

Stop a running Compose stack first to free port 8000. On macOS or Linux, run the following in the project directory. Use Python 3.12 for the same environment as CI.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip check
python -m pytest -q
python -m flask --app app run --port 8000
```

In a second terminal, repeat the example requests. Press Control+C in the server terminal to stop Flask. The Python-only path includes neither monitoring service.

The tests create a fresh Flask app per case. For example, converting 32 °F to 0 °C checks the offset in the temperature formula. Other cases check missing inputs, invalid unit groups, duplicate fields, log severity, safe 500 responses, and exact changes in metric samples.

## How the services fit together

```mermaid
flowchart TD
    Client["Client"] -->|"GET /convert"| API["Flask and Gunicorn"]
    API -->|"JSON to stdout"| Logs["Compose logs"]
    Prom["Prometheus"] -->|"GET /metrics every 5 s"| API
    Graf["Grafana"] -->|"PromQL"| Prom
    Client -->|"View dashboard"| Graf
```

- **Packaging.** The Dockerfile installs pinned dependencies before copying the two application modules. It runs Gunicorn as user 10001. One worker and four threads share one in-memory registry. Multiple processes would require a different metrics setup.
- **Startup.** Compose starts Prometheus after the API passes its health check, then starts Grafana after Prometheus reports readiness. Service names resolve on the Compose network. Published ports bind to `127.0.0.1`.
- **Observability.** The application writes one JSON event per request to standard output. A matching `X-Request-ID` connects a response to its log. Events carry UTC time, route, method, status and duration. The application leaves raw query values and exception text out of its structured events.
- **Storage.** A named volume preserves Prometheus history across normal shutdowns. Restarting the API resets its process counters. Grafana reads the checked-in dashboard and data source at startup. Local visitors have read-only access without a shared admin password.

| Example | HTTP | Application log level |
| --- | ---: | --- |
| Convert a kilometre to metres | 200 | INFO |
| Enter a non-numeric value or mix unit groups | 400 | WARNING |
| Trigger the optional demo error or encounter an unexpected exception | 500 | ERROR |

See [the monitoring exercise](docs/monitoring.md) for the panel queries, expected counter changes and a fault demonstration. See [the release guide](docs/release.md) for GitHub Actions, debugging, maintenance, evidence and the publication checklist.

## Project files

| Path | Responsibility |
| --- | --- |
| `app.py` and `converter.py` | HTTP behavior, instrumentation and independent conversion rules |
| `tests/test_api.py` | Automated tests using Flask's test client |
| `requirements*.txt` | Runtime and test dependencies |
| `Dockerfile` and `compose.yaml` | Application image and three-service stack |
| `molk.yaml` | API only, with one `converter` service and an HTTP health check |
| `compose.standalone.yaml` | Optional three-service example with the build instructions and monitoring settings in one file |
| `monitoring/` | Prometheus scrape target, Grafana provider, data source and dashboard |
| `scripts/` | One-command demonstration and HTTP verification |
| `.github/workflows/ci.yml` | Build → test → package on pushes, pull requests and manual runs |

## Run only the converter

Use this alternative when you only need the API. Shut down any stack using port 8000 first. The short port mapping in `molk.yaml` publishes port 8000 on all host interfaces. Use it on a trusted machine. The default `compose.yaml` binds to loopback.

```bash
docker compose -f molk.yaml up -d --build --wait
docker compose -f molk.yaml ps
curl -i http://127.0.0.1:8000/health
curl -i 'http://127.0.0.1:8000/convert?value=5&from_unit=km&to_unit=m'
docker compose -f molk.yaml down
```

The `converter` service builds from this folder's Dockerfile. Its health check uses Python to confirm an HTTP 200 response and the expected JSON. It allows 20 seconds for startup and checks every 10 seconds, with a 15-second timeout and three retries.

## AI assistance

AI generated the example application, tests, Docker and monitoring files, workflow, verification scripts and documentation. It ran the local checks and drafted the accompanying report.
