# Reproduce the monitoring exercise

## 1. Confirm the scrape

From the repository root, run `bash scripts/demo.sh`. Visit [Prometheus targets](http://127.0.0.1:9090/targets) and locate **converter**. The target should be UP with a recent scrape and an empty error field. Prometheus contacts `http://api:8000/metrics` over the Compose network. From the host, use `http://127.0.0.1:8000/metrics`.

In [Prometheus](http://127.0.0.1:9090/query), run the following expression. A value of 1 means the last scrape succeeded. A value of 0 means Prometheus found the target but could not scrape it.

```promql
up{job="converter"}
```

A successful health check establishes that Flask can answer a request. A successful scrape also checks that Prometheus can reach the service and parse its metrics.

## 2. Compare traffic with logs

The local error switch is off by default. The demo script enables it only for the stack it starts. Send three requests with the same endpoint and observe the different responses.

```bash
curl -i 'http://127.0.0.1:8000/convert?value=2&from_unit=km&to_unit=m'
curl -i 'http://127.0.0.1:8000/convert?value=bad&from_unit=km&to_unit=m'
curl -i -H 'X-Demo-Error: 1' 'http://127.0.0.1:8000/convert?value=2&from_unit=km&to_unit=m'
docker compose logs --no-log-prefix --tail 50 api | grep '"/convert"' | tail -n 3
```

Read the `X-Request-ID` on each response and match it to `request_id` in its log. Look for INFO with 200, WARNING with 400, and ERROR with 500. The last request takes an intentional exception path and returns a generic error. No exception message is sent to the caller.

## 3. Read or recreate the two panels

Open [Unit converter](http://127.0.0.1:3000/d/unit-converter/unit-converter). The local viewer can read the provisioned panels. The source of truth is [converter.json](../monitoring/grafana/provisioning/dashboards/json/converter.json). To make persistent changes, edit this file, restart Grafana with `docker compose restart grafana` and refresh the page. The [provider](../monitoring/grafana/provisioning/dashboards/provider.yaml) locates it, and the [data source](../monitoring/grafana/provisioning/datasources/prometheus.yaml) connects to Prometheus.

To recreate both charts in a separate Grafana instance where you have editor rights, create a dashboard, add a visualization, select Prometheus and choose **Time series**. Use the code editor for each query. Set the dashboard range to the last five minutes and refresh every five seconds.

### Conversion requests by HTTP status

```promql
sum by (status) (converter_requests_total{job="converter",route="/convert"})
```

Set the legend to `HTTP {{status}}`, decimals to zero and the legend calculation to the last non-null value. Use a stepped line so a burst of requests looks like a jump. The graph shows counts since the process started. A restart brings the counter back to zero. Select only `/convert` so probes never appear as conversions.

### Conversion latency at the 95th percentile

```promql
1000 * histogram_quantile(0.95, sum by (le) (rate(converter_request_duration_seconds_bucket{job="converter",route="/convert"}[1m])))
```

Set the unit to milliseconds, the legend to `p95 over 1 minute`, and show the last value and maximum. The histogram measures elapsed time inside the server through response preparation. Each bucket counts requests completed within its upper bound. The query estimates the time within which 95% of recent conversions completed. It keeps the bucket boundary `le`, uses one minute of counter rates and converts seconds to milliseconds. It includes failed conversions. A quiet minute can leave a gap in the graph.

## 4. Check the numbers

Run the following while the demonstration is active. The script compares new requests with a baseline and uses the exact provisioned expressions. A longer run makes the changes easier to see in screenshots.

```bash
python3 scripts/verify.py --demo-errors --rounds 30
```

| Run | HTTP 200 | HTTP 400 | HTTP 500 | Total conversions |
| --- | ---: | ---: | ---: | ---: |
| Five rounds with errors | 15 | 10 | 5 | 30 |
| Thirty rounds with errors | 90 | 60 | 30 | 180 |
| Five rounds without the fault header | 15 | 10 | 0 | 25 |

These are expected increases. Any extra browser requests also count. Allow at least two scrapes before interpreting latency. Capture the data while traffic is recent. If the Grafana data source fails, add `--direct` to the verification command to test both stored queries against Prometheus while skipping Grafana's query proxy. This diagnostic still reads the panel definitions from Grafana.

## 5. Restore normal behavior

```bash
docker compose down
docker compose up -d --wait
python3 scripts/verify.py
```

The default environment ignores the demonstration header. The manual request with that header should now succeed. Run `docker compose down` after testing. Keep the named volume if you want to review earlier samples.

## References

- [Prometheus scrape configuration](https://prometheus.io/docs/prometheus/latest/configuration/configuration/)
- [Histograms and summaries](https://prometheus.io/docs/practices/histograms/)
- [Grafana provisioning](https://grafana.com/docs/grafana/latest/administration/provisioning/)
