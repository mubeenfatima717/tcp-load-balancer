import logging
import socket
import threading
import time

import config


# Function 1: Single-server TCP handshake probe
def probe_server(ip, port, timeout):
    # Create a fresh TCP IPv4 socket for every check
    probe_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe_socket.settimeout(timeout)

    try:
        # Attempt TCP 3-way handshake
        probe_socket.connect((ip, port))
        return True
    except (socket.timeout, ConnectionRefusedError, OSError):
        # Return False cleanly if server is down, unreachable, or times out
        return False
    finally:
        # Always close the probe socket so file descriptors do not leak
        probe_socket.close()


# Function 2: Background daemon loop with consecutive failure/recovery state machine
def health_check_loop(
    servers,
    server_health,
    state_lock,
    interval=config.HEALTH_CHECK_INTERVAL,
    timeout=config.PROBE_TIMEOUT,
    failure_threshold=config.FAILURE_THRESHOLD,
    recovery_threshold=config.RECOVERY_THRESHOLD,
    stop_event=None,
):
    failure_counts = {port: 0 for _, port in servers}
    success_counts = {port: 0 for _, port in servers}

    while stop_event is None or not stop_event.is_set():
        try:
            # Take a quick snapshot of the server list outside the lock
            server_list = list(servers)

            for ip, port in server_list:
                # Probe over network without holding state_lock
                is_up = probe_server(ip, port, timeout)
                log_action = None

                # Acquire lock only for brief in-memory read and state transition
                with state_lock:
                    was_healthy = server_health[port]

                    if is_up and was_healthy:
                        # Case 1: Already healthy & probe succeeded
                        failure_counts[port] = 0
                        success_counts[port] = 0

                    elif is_up and not was_healthy:
                        # Case 2: Previously dead & probe succeeded
                        failure_counts[port] = 0
                        success_counts[port] += 1
                        if success_counts[port] < recovery_threshold:
                            log_action = (
                                logging.INFO,
                                f"Backend {ip}:{port} probe succeeded ({success_counts[port]}/{recovery_threshold})",
                            )
                        else:
                            server_health[port] = True
                            success_counts[port] = 0
                            log_action = (
                                logging.INFO,
                                f"Backend {ip}:{port} recovered - added back to pool",
                            )

                    elif not is_up and was_healthy:
                        # Case 3: Currently healthy & probe failed
                        success_counts[port] = 0
                        failure_counts[port] += 1
                        if failure_counts[port] < failure_threshold:
                            log_action = (
                                logging.WARNING,
                                f"Backend {ip}:{port} probe failed ({failure_counts[port]}/{failure_threshold})",
                            )
                        else:
                            server_health[port] = False
                            failure_counts[port] = 0
                            log_action = (
                                logging.CRITICAL,
                                f"Backend {ip}:{port} failed health check - removed from pool",
                            )

                    else:
                        # Case 4: Already dead & probe failed (reset partial recovery streak, no spam)
                        success_counts[port] = 0
                        server_health[port] = False

                # Log outside state_lock
                if log_action is not None:
                    level, msg = log_action
                    logging.log(level, msg)

        except Exception as err:
            # Prevent unexpected errors from killing the background daemon
            logging.error(f"Unexpected error in health_check_loop: {err}")

        # Wait for the next check cycle
        if stop_event is not None:
            stop_event.wait(interval)
        else:
            time.sleep(interval)


# Function 3: Launch the health-checker thread in the background
def start_health_checker(
    servers,
    server_health,
    state_lock,
    interval=config.HEALTH_CHECK_INTERVAL,
    timeout=config.PROBE_TIMEOUT,
    failure_threshold=config.FAILURE_THRESHOLD,
    recovery_threshold=config.RECOVERY_THRESHOLD,
    stop_event=None,
):
    checker_thread = threading.Thread(
        target=health_check_loop,
        args=(
            servers,
            server_health,
            state_lock,
            interval,
            timeout,
            failure_threshold,
            recovery_threshold,
            stop_event,
        ),
        daemon=True,
    )
    checker_thread.start()
    logging.info(
        f"Health-checker daemon started (interval: {interval}s, timeout: {timeout}s, "
        f"failure_threshold: {failure_threshold}, recovery_threshold: {recovery_threshold})"
    )
    return checker_thread


# Standalone test block
if __name__ == "__main__":
    from load_balancer.state import servers, server_health, state_lock

    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    stop_event = threading.Event()
    start_health_checker(servers, server_health, state_lock, stop_event=stop_event)

    try:
        while True:
            time.sleep(1.5)
            with state_lock:
                current_health = dict(server_health)
            print(f"Current server health: {current_health}")
    except KeyboardInterrupt:
        logging.info("Stopping standalone health-checker test...")
        stop_event.set()