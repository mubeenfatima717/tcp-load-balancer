import argparse
import logging
import socket
import threading

from config import (
    CONNECT_TIMEOUT,
    DEFAULT_ALGORITHM,
    HEALTH_CHECK_INTERVAL,
    PROBE_TIMEOUT,
    PROXY_HOST,
    PROXY_PORT,
)
from load_balancer import scheduler, state
from load_balancer.health_checker import start_health_checker


def forward_bytes(source, destination, half_close=False):
    """Continuously copy raw bytes from source socket to destination socket."""
    try:
        while True:
            data = source.recv(4096)
            if not data:
                if half_close:
                    try:
                        destination.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass
                break
            destination.sendall(data)
    except OSError:
        try:
            destination.close()
        except OSError:
            pass
    finally:
        if not half_close:
            try:
                destination.close()
            except OSError:
                pass


def handle_client(client_socket, client_address, algorithm):
    """Handle one client session: pick backend via scheduler, forward both ways, clean up."""
    backend_socket = None
    assigned_port = None

    try:
        # Select healthy backend & increment active_connections atomically under state_lock
        selected = scheduler.acquire_backend(algorithm)
        if selected is None:
            logging.critical(
                f"All backends are DOWN. Dropping client {client_address[0]}:{client_address[1]}."
            )
            return

        backend_host, backend_port = selected
        assigned_port = backend_port

        # Connect to backend outside state_lock so other threads never block
        backend_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        backend_socket.settimeout(CONNECT_TIMEOUT)
        backend_socket.connect((backend_host, backend_port))
        backend_socket.settimeout(None)

        logging.info(
            f"Routed client {client_address[0]}:{client_address[1]} -> "
            f"{backend_host}:{backend_port} (algo: {algorithm})"
        )

        t_client_to_backend = threading.Thread(
            target=forward_bytes,
            args=(client_socket, backend_socket, True),
            daemon=True,
        )
        t_backend_to_client = threading.Thread(
            target=forward_bytes,
            args=(backend_socket, client_socket, False),
            daemon=True,
        )

        t_client_to_backend.start()
        t_backend_to_client.start()
        t_client_to_backend.join()
        t_backend_to_client.join()

    except (OSError, socket.timeout) as err:
        logging.error(
            f"Connection failed for client {client_address[0]}:{client_address[1]} -> "
            f"port {assigned_port}: {err}"
        )
    finally:
        if assigned_port is not None:
            state.decrement_connections(assigned_port)
        if backend_socket is not None:
            try:
                backend_socket.close()
            except OSError:
                pass
        try:
            client_socket.close()
        except OSError:
            pass


def status_monitor_loop(stop_event, interval=5.0):
    """Log backend health, active connections, and total distribution every 5 seconds."""
    while not stop_event.wait(interval):
        with state.state_lock:
            parts = []
            for _, port in state.servers:
                health_str = "UP" if state.server_health.get(port, False) else "DOWN"
                active = state.active_connections.get(port, 0)
                total = state.total_requests.get(port, 0)
                parts.append(f"{port}:{health_str}(active={active}, total={total})")
        logging.info("Status | " + " | ".join(parts))


def start_proxy(algorithm):
    """Start background health checker, status monitor, and TCP listener on port 8080."""
    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    stop_event = threading.Event()

    # Launch Mubeen's health-checker daemon before accepting clients
    start_health_checker(
        state.servers,
        state.server_health,
        state.state_lock,
        interval=HEALTH_CHECK_INTERVAL,
        timeout=PROBE_TIMEOUT,
        stop_event=stop_event,
    )

    # Periodic live status view
    status_thread = threading.Thread(
        target=status_monitor_loop,
        args=(stop_event, 5.0),
        daemon=True,
    )
    status_thread.start()

    server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    try:
        server_socket.bind((PROXY_HOST, PROXY_PORT))
        server_socket.listen(128)
        server_socket.settimeout(1.0)
        logging.info(
            f"Load Balancer listening on {PROXY_HOST}:{PROXY_PORT} (algorithm: {algorithm})"
        )

        while True:
            try:
                client_socket, client_address = server_socket.accept()
            except socket.timeout:
                continue

            client_thread = threading.Thread(
                target=handle_client,
                args=(client_socket, client_address, algorithm),
                daemon=True,
            )
            client_thread.start()

    except KeyboardInterrupt:
        logging.info("Shutting down Load Balancer...")
    finally:
        stop_event.set()
        server_socket.close()


def parse_args():
    parser = argparse.ArgumentParser(description="Layer 4 TCP Load Balancer")
    parser.add_argument(
        "--algo",
        choices=["round_robin", "least_connections"],
        default=DEFAULT_ALGORITHM,
        help="Load balancing algorithm (default from config.py)",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    start_proxy(args.algo)