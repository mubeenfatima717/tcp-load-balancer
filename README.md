# TCP Load Balancer with Health Checks and Failover

## 1. Project Overview

This project is a Layer 4 TCP load balancer written in Python. It accepts client connections on port `8080` and distributes them across three backend servers on ports `9001`, `9002`, and `9003`.

It supports Round-Robin and Least-Connections routing. A background TCP health checker monitors the backends, removes failed servers from the selection pool, and adds them back after successful recovery checks. In the local demo, failure detection and routing around a failed backend are designed to occur in under 5 seconds; the exact time depends on probe timing and the test environment.

## 2. Project Structure

```text
 tcp-load-balancer/
 ├── artifacts/
 │   ├── pcaps/
 │   │   ├── failover_recovery.pcapng
 │   │   └── normal_routing.pcapng
 │   └── results/
 │       ├── scenario1_round_robin.csv
 │       ├── scenario1_least_connections.csv
 │       ├── scenario1_least_connections_uniform.csv
 │       ├── scenario2_round_robin_sweep.csv
 │       ├── scenario2_least_connections_sweep.csv
 │       ├── traffic_distribution.png
 │       └── latency_vs_concurrency.png
 ├── backends/
 │   └── backend_server.py
 ├── experiments/
 │   ├── load_generator.py
 │   └── plot_results.py
 ├── load_balancer/
 │   ├── __init__.py
 │   ├── state.py
 │   ├── scheduler.py
 │   ├── health_checker.py
 │   └── proxy.py
 ├── config.py
 ├── requirements.txt
 └── README.md
```

The `.pcapng` files are example packet captures. They can be opened in Wireshark. The CSV files contain saved experiment measurements, and the PNG files are the generated charts.

## 3. Prerequisites

- Windows 10 or Windows 11.
- Python 3 installed and available from PowerShell (`py` or `python`).
- Wireshark with Npcap installed is optional. It is only needed to capture new `.pcapng` files. During Npcap installation, enable the Npcap Loopback Adapter / loopback traffic capture option.

## 4. Installation & Setup

Open PowerShell in the project root folder (the folder containing `config.py`). Create and activate a virtual environment:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation scripts, allow it for the current PowerShell window and activate again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

Install the project dependencies:

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

`socket`, `threading`, `logging`, `argparse`, and `csv` are part of Python's standard library, so they do not need separate installation. `matplotlib` is listed in `requirements.txt` and is used to generate the charts.

## 5. Configuration

Edit `config.py` to change the main settings:

| Setting | Purpose | Current value |
|---|---|---|
| `PROXY_HOST` | Address used by the proxy listener | `127.0.0.1` |
| `PROXY_PORT` | Port used by clients to connect to the proxy | `8080` |
| `BACKEND_SERVERS` | Backend IP addresses and ports | `127.0.0.1:9001`, `:9002`, `:9003` |
| `DEFAULT_ALGORITHM` | Algorithm used if no command-line option is supplied | `round_robin` |
| `HEALTH_CHECK_INTERVAL` | Wait between health-check cycles, in seconds | `1.0` |
| `PROBE_TIMEOUT` | Maximum wait for an individual TCP probe, in seconds | `1.0` |
| `FAILURE_THRESHOLD` | Consecutive failed probes before a backend is marked DOWN | `2` |
| `RECOVERY_THRESHOLD` | Consecutive successful probes before a DOWN backend is marked UP | `2` |

The proxy's `--algo` option selects the routing algorithm. The accepted values are `round_robin` and `least_connections`:

```powershell
python -m load_balancer.proxy --algo round_robin
python -m load_balancer.proxy --algo least_connections
```

If `--algo` is omitted, the value of `DEFAULT_ALGORITHM` in `config.py` is used. The proxy also uses `CONNECT_TIMEOUT = 2.0` from `config.py` when it connects to a selected backend.

## 6. How to Start & Example Usage

Keep each backend and the proxy running in its own PowerShell terminal. In every terminal, change to the project root folder and activate `.venv` first.

**Terminal 1 — backend on port 9001:**

```powershell
python backends/backend_server.py --port 9001
```

**Terminal 2 — backend on port 9002:**

```powershell
python backends/backend_server.py --port 9002
```

**Terminal 3 — backend on port 9003:**

```powershell
python backends/backend_server.py --port 9003
```

**Terminal 4 — start the proxy with Round-Robin:**

```powershell
python -m load_balancer.proxy --algo round_robin
```

To use Least-Connections instead, stop the proxy with `Ctrl+C` and run:

```powershell
python -m load_balancer.proxy --algo least_connections
```

**Terminal 5 — send a quick test through the proxy:**

```powershell
python experiments/load_generator.py --host 127.0.0.1 --port 8080 -n 1
```

The load generator sends `PING` and reads the backend response, for example `ACK from 9001`. The response identifies which backend handled the connection. The proxy terminal also logs the selected backend. The load generator's default single-test target is port `9001`, so specify `--port 8080` to test through the proxy.

To stop a backend or the proxy, press `Ctrl+C` in its terminal.

## 7. How to Run Experiments (Scenarios 1, 2 & 3) and Generate Graphs

Run the experiments from the project root. Keep all three backends and the proxy running while a load test is in progress. The commands below use the actual options supported by `experiments/load_generator.py`.

### Scenario 1 — 30 connections and backend traffic distribution

The Scenario 1 CSV writer appends a new row to an existing file. The plotting script reads the first data row in each Scenario 1 CSV. To make sure the charts use the fresh measurements from this run, remove the old Scenario 1 CSV files before starting (this does not delete the other artifacts):

```powershell
Remove-Item artifacts/results/scenario1_round_robin.csv, artifacts/results/scenario1_least_connections.csv, artifacts/results/scenario1_least_connections_uniform.csv -ErrorAction SilentlyContinue
```

First, start all three backends with no delay using the commands in Section 6. Start the proxy with Round-Robin:

```powershell
python -m load_balancer.proxy --algo round_robin
```

In another terminal, run 30 concurrent connections and save the Round-Robin result:

```powershell
python experiments/load_generator.py --port 8080 -n 30 --label round_robin --save artifacts/results/scenario1_round_robin.csv
```

Stop the proxy with `Ctrl+C`, start it with Least-Connections, and run the uniform-backend test:

```powershell
python -m load_balancer.proxy --algo least_connections
```

```powershell
python experiments/load_generator.py --port 8080 -n 30 --label least_connections_uniform --save artifacts/results/scenario1_least_connections_uniform.csv
```

**Optional-delay test:** To make backend `9001` respond more slowly, stop its current process with `Ctrl+C` and restart it in its own terminal with a delay of `0.2` seconds:

```powershell
python backends/backend_server.py --port 9001 --delay 0.2
```

Keep backends `9002` and `9003` running without a delay. With the proxy still using Least-Connections, run:

```powershell
python experiments/load_generator.py --port 8080 -n 30 --label least_connections_loaded --save artifacts/results/scenario1_least_connections.csv
```

The `--delay` option belongs to `backend_server.py`, not to the load generator. It adds a response-processing delay to that backend. This test helps show how the Least-Connections algorithm behaves when one backend responds more slowly. Restore backend `9001` without `--delay` after the test if you want all backends to have the same response delay.

### Scenario 2 — concurrency sweep from 10 to 50

This mode tests 10, 20, 30, 40, and 50 concurrent connections. With all three backends running normally, start the proxy with Round-Robin:

```powershell
python -m load_balancer.proxy --algo round_robin
```

Run the direct-backend baseline comparison against the proxy and save the results:

```powershell
python experiments/load_generator.py --mode sweep --compare --port 8080 --baseline-port 9001 --label round_robin_sweep --save artifacts/results/scenario2_round_robin_sweep.csv
```

Stop the proxy with `Ctrl+C`, start it with Least-Connections, and run the second sweep:

```powershell
python -m load_balancer.proxy --algo least_connections
```

```powershell
python experiments/load_generator.py --mode sweep --compare --port 8080 --baseline-port 9001 --label least_connections_sweep --save artifacts/results/scenario2_least_connections_sweep.csv
```

For each connection level, `--compare` measures a direct connection to backend `9001` as the baseline and then measures a connection through the proxy on port `8080`. It records latency, throughput, dropped connections, and backend distribution. The sweep levels are defined in `load_generator.py`; the current CLI does not provide a separate option to change them.

### Scenario 3 — continuous traffic, backend failure, and recovery

Start all three backends and the proxy. For example, start the proxy with Round-Robin:

```powershell
python -m load_balancer.proxy --algo round_robin
```

Start continuous traffic through the proxy for 60 seconds at approximately 12 requests per second:

```powershell
python experiments/load_generator.py --mode continuous --port 8080 --duration 60 --rate 12
```

While the continuous test is running, open another PowerShell window. Find the process ID (PID) listening on port `9002`:

```powershell
netstat -ano | findstr :9002
```

Find the PID in the last column of the `LISTENING` row. Stop that backend process (replace `<pid>` with the actual number):

```powershell
taskkill /F /PID <pid>
```

The health checker should detect consecutive failed probes and mark backend `9002` as DOWN. New client connections should then be sent to the remaining healthy backends. Existing TCP sessions to the stopped backend can fail; they are not moved to another backend.

To demonstrate recovery, start backend `9002` again in a new terminal:

```powershell
python backends/backend_server.py --port 9002
```

After the required consecutive successful probes, the health checker marks it UP and it becomes eligible for new connections again. The proxy terminal logs health changes and periodic backend status. The continuous test ends after the selected duration.

**Windows note:** `netstat -ano | findstr :9002` may show more than one matching row. Use the PID from the row whose state is `LISTENING`. Do not use the PID of the PowerShell window or of an unrelated connection.

### Generate the charts

The plotting script reads the Scenario 1 and Scenario 2 CSV files from `artifacts/results/`. After those experiment files exist, run:

```powershell
python experiments/plot_results.py
```

It generates or replaces these two files:

- `artifacts/results/traffic_distribution.png` — compares how many connections each backend received in the Scenario 1 result files.
- `artifacts/results/latency_vs_concurrency.png` — compares direct-baseline and proxy average latency across the Scenario 2 connection levels for both algorithms.

The plotting script expects the CSV files with the exact filenames listed above. Run Scenarios 1 and 2 before plotting if you are reproducing the experiment from scratch.

### Wireshark packet capture on Windows (optional)

The repository already includes `artifacts/pcaps/normal_routing.pcapng` and `artifacts/pcaps/failover_recovery.pcapng`. To capture new traffic, install Wireshark with Npcap and enable the Npcap Loopback Adapter / loopback traffic capture support. In Wireshark, select the loopback capture adapter (often shown as **Adapter for loopback traffic capture** or **Npcap Loopback Adapter**) because the project uses `127.0.0.1` addresses.

Start capturing before running the proxy and load-generator commands. A useful display filter for the proxy and backend TCP ports is:

```text
tcp.port == 8080 || tcp.port == 9001 || tcp.port == 9002 || tcp.port == 9003
```

Stop the capture and save it as a `.pcapng` file under `artifacts/pcaps/`. Wireshark is not required to run the Python load balancer or its experiments.

## 8. Known Limitations

- This is a Layer 4 TCP proxy. It forwards raw TCP bytes and does not parse Layer 7 protocols such as HTTP headers, URLs, or cookies.
- It does not decrypt SSL/TLS traffic, so it cannot inspect HTTPS content.
- If a backend crashes, active TCP sessions connected to that backend can fail. The proxy does not transparently migrate an existing session to another backend. Health checks and failover affect new backend selections after a server is marked DOWN.
- The health checker uses TCP connection probes. A successful probe confirms that a TCP connection can be made to the backend port; it does not verify application-level correctness.
- The project is configured for local testing on `127.0.0.1`; it is a teaching/demo implementation, not a production-hardened load balancer.

## 9. External Libraries & References

- **Python standard library:** `socket` for TCP networking; `threading` for concurrent client handling and background health checks. The project also uses standard modules such as `logging`, `argparse`, `csv`, and `time`.
- **Matplotlib:** Used by `experiments/plot_results.py` to create the result charts.
- **Wireshark / Npcap:** Optional tools for capturing and inspecting local TCP traffic.
- **RFC 9293 — Transmission Control Protocol (TCP):** https://www.rfc-editor.org/rfc/rfc9293
- **HAProxy documentation:** TCP health-check concepts were used as design inspiration; this project implements its own Python TCP connection probes and does not run HAProxy. https://www.haproxy.com/documentation/
