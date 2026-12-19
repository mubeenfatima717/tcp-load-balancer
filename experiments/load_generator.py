import argparse
import csv
import os
import re
import socket
import threading
import time
from collections import Counter
from datetime import datetime


# function 1: simulate a single client sending one tcp request and measuring latency
def send_single_request(host, port, request_id, results, results_lock, timeout=5.0):
    client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    client_socket.settimeout(timeout)

    try:
        # start high-resolution timer before connecting
        start = time.perf_counter()
        client_socket.connect((host, port))

        # send ping request and read server reply
        client_socket.sendall(b"PING")
        data = client_socket.recv(1024)

        # if server closed without sending data, treat as dropped connection
        if not data:
            with results_lock:
                results.append((False, None, "empty response from server"))
            return

        end = time.perf_counter()
        latency_ms = (end - start) * 1000.0
        response_text = data.decode("utf-8", errors="replace").strip()

        # safely record successful request and response text
        with results_lock:
            results.append((True, latency_ms, response_text))

    except (socket.timeout, ConnectionRefusedError, ConnectionResetError, OSError) as err:
        # safely record failed or dropped connection
        with results_lock:
            results.append((False, None, str(err)))

    finally:
        # always close socket so file descriptors never leak
        client_socket.close()


# helper: execute one concurrent batch of N connections and return metrics dict
def execute_batch(host, port, num_connections, timeout=5.0):
    results = []
    results_lock = threading.Lock()
    threads = []

    batch_start = time.perf_counter()

    for req_id in range(num_connections):
        thread = threading.Thread(
            target=send_single_request,
            args=(host, port, req_id, results, results_lock, timeout),
        )
        threads.append(thread)
        thread.start()

    for thread in threads:
        thread.join()

    batch_end = time.perf_counter()
    total_duration = batch_end - batch_start

    total = len(results)
    latencies = [lat for ok, lat, _ in results if ok]
    responses = [msg for ok, _, msg in results if ok]
    successful = len(latencies)
    dropped = total - successful
    drop_rate = (dropped / total) * 100.0 if total > 0 else 0.0

    backend_counts = Counter()
    for msg in responses:
        match = re.search(r"ACK from (\d+)", msg)
        if match:
            backend_counts[int(match.group(1))] += 1

    if successful > 0:
        avg_latency = sum(latencies) / successful
        min_latency = min(latencies)
        max_latency = max(latencies)
    else:
        avg_latency = None
        min_latency = None
        max_latency = None

    throughput = (successful / total_duration) if total_duration > 0 else 0.0

    return {
        "total": total,
        "successful": successful,
        "dropped": dropped,
        "drop_rate": drop_rate,
        "avg_latency_ms": avg_latency,
        "min_latency_ms": min_latency,
        "max_latency_ms": max_latency,
        "throughput_rps": throughput,
        "total_duration_s": total_duration,
        "backend_counts": backend_counts,
    }


def print_batch_summary(host, port, summary, label=""):
    title_label = f" [{label}]" if label else ""
    print(f"\nLoad Test Results ({host}:{port}){title_label}")
    print(
        f"Total: {summary['total']} | Successful: {summary['successful']} | "
        f"Dropped: {summary['dropped']} | Drop Rate: {summary['drop_rate']:.2f}%"
    )

    if summary["successful"] > 0:
        print(
            f"Latency (ms) -> Avg: {summary['avg_latency_ms']:.2f} ms | "
            f"Min: {summary['min_latency_ms']:.2f} ms | Max: {summary['max_latency_ms']:.2f} ms"
        )
    else:
        print("Latency (ms) -> N/A (0 successful connections)")

    print(
        f"Throughput: {summary['throughput_rps']:.2f} requests/sec "
        f"(total time: {summary['total_duration_s']:.3f}s)"
    )

    backend_counts = summary["backend_counts"]
    if backend_counts:
        display_ports = sorted(
            set(backend_counts.keys()) | ({9001, 9002, 9003} if port == 8080 else set())
        )
        dist_parts = []
        for p in display_ports:
            cnt = backend_counts[p]
            pct = (cnt / summary["successful"]) * 100.0 if summary["successful"] > 0 else 0.0
            dist_parts.append(f"{p}: {cnt} ({pct:.2f}%)")
        print("Traffic Distribution -> " + " | ".join(dist_parts))


# function 2: single-batch concurrent test (Scenario 1 & baseline)
def run_load_test(host, port, num_connections, timeout=5.0, label="", save_path=None):
    summary = execute_batch(host, port, num_connections, timeout)
    print_batch_summary(host, port, summary, label)

    backend_counts = summary["backend_counts"]
    successful = summary["successful"]
    c9001, c9002, c9003 = backend_counts[9001], backend_counts[9002], backend_counts[9003]
    p9001 = (c9001 / successful) * 100.0 if successful > 0 else 0.0
    p9002 = (c9002 / successful) * 100.0 if successful > 0 else 0.0
    p9003 = (c9003 / successful) * 100.0 if successful > 0 else 0.0

    if save_path:
        parent_dir = os.path.dirname(save_path)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
        file_exists = os.path.isfile(save_path) and os.path.getsize(save_path) > 0
        with open(save_path, mode="a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow([
                    "timestamp", "label", "host", "port", "total", "successful",
                    "dropped", "drop_rate_pct", "avg_latency_ms", "min_latency_ms",
                    "max_latency_ms", "throughput_rps", "total_duration_s",
                    "count_9001", "count_9002", "count_9003",
                    "pct_9001", "pct_9002", "pct_9003",
                ])
            writer.writerow([
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                label,
                host,
                port,
                summary["total"],
                successful,
                summary["dropped"],
                round(summary["drop_rate"], 2),
                round(summary["avg_latency_ms"], 2) if summary["avg_latency_ms"] is not None else "",
                round(summary["min_latency_ms"], 2) if summary["min_latency_ms"] is not None else "",
                round(summary["max_latency_ms"], 2) if summary["max_latency_ms"] is not None else "",
                round(summary["throughput_rps"], 2),
                round(summary["total_duration_s"], 4),
                c9001,
                c9002,
                c9003,
                round(p9001, 2),
                round(p9002, 2),
                round(p9003, 2),
            ])
        print(f"Saved results to {save_path}")

    return summary


# function 3: stress load sweep across 10..50 connections (Scenario 2)
def run_sweep_test(
    host,
    baseline_port=9001,
    proxy_port=8080,
    compare=True,
    levels=(10, 20, 30, 40, 50),
    timeout=5.0,
    label="",
    save_path=None,
):
    rows = []
    print(f"\nStarting Stress Sweep ({list(levels)}) [compare={compare}] {f'[{label}]' if label else ''}")

    for n in levels:
        if compare:
            base = execute_batch(host, baseline_port, n, timeout)
            time.sleep(0.15)
            prox = execute_batch(host, proxy_port, n, timeout)
            time.sleep(0.15)

            if base["avg_latency_ms"] is not None and prox["avg_latency_ms"] is not None:
                overhead_ms = prox["avg_latency_ms"] - base["avg_latency_ms"]
                overhead_str = f"{overhead_ms:.2f} ms"
            else:
                overhead_ms = None
                overhead_str = "N/A"

            print(
                f"n={n:<2} | Baseline({baseline_port}): avg={base['avg_latency_ms']:.2f}ms, "
                f"drop={base['drop_rate']:.2f}%, thr={base['throughput_rps']:.2f} rps | "
                f"Proxy({proxy_port}): avg={prox['avg_latency_ms']:.2f}ms, "
                f"drop={prox['drop_rate']:.2f}%, thr={prox['throughput_rps']:.2f} rps | "
                f"Overhead: {overhead_str}"
                if base["avg_latency_ms"] is not None and prox["avg_latency_ms"] is not None
                else f"n={n:<2} | Baseline drop={base['drop_rate']:.2f}% | Proxy drop={prox['drop_rate']:.2f}%"
            )

            bc = prox["backend_counts"]
            rows.append([
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                label,
                n,
                baseline_port,
                proxy_port,
                base["successful"],
                base["dropped"],
                round(base["drop_rate"], 2),
                round(base["avg_latency_ms"], 2) if base["avg_latency_ms"] is not None else "",
                round(base["min_latency_ms"], 2) if base["min_latency_ms"] is not None else "",
                round(base["max_latency_ms"], 2) if base["max_latency_ms"] is not None else "",
                round(base["throughput_rps"], 2),
                prox["successful"],
                prox["dropped"],
                round(prox["drop_rate"], 2),
                round(prox["avg_latency_ms"], 2) if prox["avg_latency_ms"] is not None else "",
                round(prox["min_latency_ms"], 2) if prox["min_latency_ms"] is not None else "",
                round(prox["max_latency_ms"], 2) if prox["max_latency_ms"] is not None else "",
                round(prox["throughput_rps"], 2),
                round(overhead_ms, 2) if overhead_ms is not None else "",
                bc[9001],
                bc[9002],
                bc[9003],
            ])
        else:
            res = execute_batch(host, proxy_port, n, timeout)
            time.sleep(0.15)
            print_batch_summary(host, proxy_port, res, label=f"{label}_n{n}" if label else f"n{n}")

    if save_path and compare:
        parent_dir = os.path.dirname(save_path)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
        with open(save_path, mode="w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow([
                "timestamp", "label", "connections", "baseline_port", "proxy_port",
                "baseline_successful", "baseline_dropped", "baseline_drop_rate_pct",
                "baseline_avg_latency_ms", "baseline_min_latency_ms", "baseline_max_latency_ms",
                "baseline_throughput_rps",
                "proxy_successful", "proxy_dropped", "proxy_drop_rate_pct",
                "proxy_avg_latency_ms", "proxy_min_latency_ms", "proxy_max_latency_ms",
                "proxy_throughput_rps", "proxy_overhead_ms",
                "count_9001", "count_9002", "count_9003",
            ])
            writer.writerows(rows)
        print(f"\nSaved sweep results to {save_path}")


# function 4: continuous traffic stream for failover/recovery observation (Scenario 3 & Wireshark)
def run_continuous_test(host, port, duration=40, rate=12, timeout=2.0):
    print(f"\nStarting continuous traffic to {host}:{port} for {duration}s (~{rate} req/s)...")
    start_time = time.perf_counter()
    interval = 1.0 / rate

    total_sent = 0
    total_ok = 0
    total_dropped = 0
    total_counts = Counter()
    all_latencies = []

    second_idx = 0
    while True:
        elapsed = time.perf_counter() - start_time
        if elapsed >= duration:
            break

        second_idx += 1
        win_results = []
        win_lock = threading.Lock()
        win_threads = []

        win_start = time.perf_counter()
        for i in range(rate):
            if (time.perf_counter() - start_time) >= duration:
                break
            t = threading.Thread(
                target=send_single_request,
                args=(host, port, i, win_results, win_lock, timeout),
            )
            win_threads.append(t)
            t.start()
            time.sleep(interval)

        for t in win_threads:
            t.join()

        win_ok = [lat for ok, lat, _ in win_results if ok]
        win_msgs = [msg for ok, _, msg in win_results if ok]
        win_sent = len(win_results)
        win_drop = win_sent - len(win_ok)

        win_counts = Counter()
        for msg in win_msgs:
            m = re.search(r"ACK from (\d+)", msg)
            if m:
                p = int(m.group(1))
                win_counts[p] += 1
                total_counts[p] += 1

        total_sent += win_sent
        total_ok += len(win_ok)
        total_dropped += win_drop
        all_latencies.extend(win_ok)

        ts = datetime.now().strftime("%H:%M:%S")
        print(
            f"[{ts}] t={second_idx:2d}s | Sent: {win_sent:2d} | OK: {len(win_ok):2d} | "
            f"Dropped: {win_drop:2d} | 9001: {win_counts[9001]:2d} | "
            f"9002: {win_counts[9002]:2d} | 9003: {win_counts[9003]:2d}"
        )

        win_elapsed = time.perf_counter() - win_start
        if win_elapsed < 1.0:
            time.sleep(1.0 - win_elapsed)

    total_time = time.perf_counter() - start_time
    drop_rate = (total_dropped / total_sent) * 100.0 if total_sent > 0 else 0.0
    avg_lat = (sum(all_latencies) / len(all_latencies)) if all_latencies else 0.0
    print(f"\nContinuous Test Complete ({total_time:.2f}s)")
    print(
        f"Total: {total_sent} | Successful: {total_ok} | Dropped: {total_dropped} | "
        f"Drop Rate: {drop_rate:.2f}% | Avg Latency: {avg_lat:.2f} ms"
    )
    if total_ok > 0:
        print(
            f"Overall Distribution -> 9001: {total_counts[9001]} "
            f"({total_counts[9001] / total_ok * 100:.2f}%) | "
            f"9002: {total_counts[9002]} ({total_counts[9002] / total_ok * 100:.2f}%) | "
            f"9003: {total_counts[9003]} ({total_counts[9003] / total_ok * 100:.2f}%)"
        )


# function 5: parse command line arguments and launch selected mode
def main():
    parser = argparse.ArgumentParser(description="concurrent tcp load generator")
    parser.add_argument("--host", default="127.0.0.1", help="target server host")
    parser.add_argument("--port", type=int, default=None, help="target server port")
    parser.add_argument("-n", "--connections", type=int, default=10, help="number of concurrent connections")
    parser.add_argument("--timeout", type=float, default=5.0, help="socket timeout in seconds")
    parser.add_argument("--label", default="", help="experiment label for logs and CSV output")
    parser.add_argument("--save", default=None, help="optional CSV file path to save results")
    parser.add_argument(
        "--mode",
        choices=["single", "sweep", "continuous"],
        default="single",
        help="execution mode: single batch, concurrency sweep, or continuous stream",
    )
    parser.add_argument("--compare", action="store_true", help="compare baseline (9001) vs proxy (8080) in sweep mode")
    parser.add_argument("--baseline-port", type=int, default=9001, help="direct backend port for baseline sweep")
    parser.add_argument("--duration", type=int, default=40, help="duration in seconds for continuous mode")
    parser.add_argument("--rate", type=int, default=12, help="requests per second for continuous mode")
    args = parser.parse_args()

    if args.mode == "sweep":
        proxy_port = args.port if args.port is not None else 8080
        run_sweep_test(
            args.host,
            baseline_port=args.baseline_port,
            proxy_port=proxy_port,
            compare=args.compare,
            timeout=args.timeout,
            label=args.label,
            save_path=args.save,
        )
    elif args.mode == "continuous":
        target_port = args.port if args.port is not None else 8080
        cont_timeout = args.timeout if args.timeout != 5.0 else 2.0
        run_continuous_test(
            args.host,
            target_port,
            duration=args.duration,
            rate=args.rate,
            timeout=cont_timeout,
        )
    else:
        target_port = args.port if args.port is not None else 9001
        run_load_test(
            args.host,
            target_port,
            args.connections,
            args.timeout,
            args.label,
            args.save,
        )


if __name__ == "__main__":
    main()