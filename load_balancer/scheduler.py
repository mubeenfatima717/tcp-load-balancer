from load_balancer import state

# Remembers the next position in state.servers for Round-Robin
_rr_index = 0


def _pick_round_robin_locked():
    """Pick the next healthy server in rotation. (Caller must hold state.state_lock.)"""
    global _rr_index
    total = len(state.servers)

    for offset in range(total):
        idx = (_rr_index + offset) % total
        host, port = state.servers[idx]
        if state.server_health.get(port, False):
            _rr_index = (idx + 1) % total
            return (host, port)

    return None


def _pick_least_connections_locked():
    """Pick the healthy server with the fewest active connections. (Caller holds state.state_lock.)"""
    healthy = [
        (host, port)
        for host, port in state.servers
        if state.server_health.get(port, False)
    ]
    if not healthy:
        return None

    return min(healthy, key=lambda server: state.active_connections.get(server[1], 0))


def select_backend(algorithm="round_robin"):
    """Thread-safely pick a healthy (host, port) for the chosen algorithm, or None."""
    with state.state_lock:
        if algorithm == "round_robin":
            return _pick_round_robin_locked()
        elif algorithm == "least_connections":
            return _pick_least_connections_locked()
        else:
            raise ValueError(f"Unknown algorithm: {algorithm}")


def acquire_backend(algorithm="round_robin"):
    """Pick a healthy backend and increment active_connections atomically under state_lock."""
    with state.state_lock:
        if algorithm == "round_robin":
            selected = _pick_round_robin_locked()
        elif algorithm == "least_connections":
            selected = _pick_least_connections_locked()
        else:
            raise ValueError(f"Unknown algorithm: {algorithm}")

        if selected is not None:
            _, port = selected
            state.active_connections[port] += 1
            state.total_requests[port] += 1

        return selected