
import csv
import os
import matplotlib.pyplot as plt


RESULTS = "artifacts/results"


# Read Scenario 1: Backend Traffic Distribution
def plot_traffic_distribution():

    files = [
        ("Round-Robin", "scenario1_round_robin.csv"),
        ("Least-Connections (Loaded)", "scenario1_least_connections.csv"),
        ("Least-Connections (Uniform)", "scenario1_least_connections_uniform.csv")
    ]

    ports = ["9001", "9002", "9003"]
    x_positions = [0, 1, 2]
    bar_width = 0.25

    plt.figure(figsize=(10, 6))

    for i, (label, filename) in enumerate(files):

        filepath = os.path.join(RESULTS, filename)

        with open(filepath, "r", newline="") as file:
            reader = csv.DictReader(file)
            row = next(reader)

        counts = [
            int(row["count_9001"]),
            int(row["count_9002"]),
            int(row["count_9003"])
        ]

        positions = [
            x + (i - 1) * bar_width
            for x in x_positions
        ]

        bars = plt.bar(
            positions,
            counts,
            bar_width,
            label=label
        )

        # Display the number above each bar
        for bar in bars:

            height = bar.get_height()

            plt.text(
                bar.get_x() + bar.get_width() / 2,
                height + 0.15,
                str(int(height)),
                ha="center",
                va="bottom",
                fontsize=10
            )

    plt.title(
        "Scenario 1: Backend Traffic Distribution",
        fontsize=13
    )

    plt.xlabel("Backend Server Port")
    plt.ylabel("Number of Connections")

    plt.xticks(x_positions, ports)

    plt.legend()
    plt.grid(axis="y", alpha=0.25)

    plt.ylim(bottom=0, top=18)
    plt.tight_layout()

    plt.savefig(
        os.path.join(RESULTS, "traffic_distribution.png"),
        dpi=200,
        bbox_inches="tight"
    )

    plt.close()


# Read Scenario 2: Latency vs Concurrency
def plot_latency_vs_concurrency():

    files = [
        ("Round-Robin", "scenario2_round_robin_sweep.csv"),
        ("Least-Connections", "scenario2_least_connections_sweep.csv")
    ]

    plt.figure(figsize=(11, 7))

    # Different label positions for the four lines
    label_positions = {
        "Round-Robin Baseline": (-9, -20),
        "Round-Robin Proxy": (-9, 12),
        "Least-Connections Baseline": (9, -20),
        "Least-Connections Proxy": (9, 12)
    }

    for label, filename in files:

        filepath = os.path.join(RESULTS, filename)

        connections = []
        baseline = []
        proxy = []

        with open(filepath, "r", newline="") as file:

            reader = csv.DictReader(file)

            for row in reader:

                connections.append(int(row["connections"]))

                baseline.append(
                    float(row["baseline_avg_latency_ms"])
                )

                proxy.append(
                    float(row["proxy_avg_latency_ms"])
                )

        # Plot direct baseline measurements
        plt.plot(
            connections,
            baseline,
            marker="o",
            linewidth=2,
            markersize=7,
            label=label + " - Direct Baseline"
        )

        # Plot load-balanced proxy measurements
        plt.plot(
            connections,
            proxy,
            marker="s",
            linewidth=2,
            markersize=7,
            label=label + " - Proxy"
        )

        # Select separate label positions for each line
        baseline_key = label + " Baseline"
        proxy_key = label + " Proxy"

        # Display baseline values
        for x, y in zip(connections, baseline):

            plt.annotate(
                f"{y:.2f}",
                (x, y),
                xytext=label_positions[baseline_key],
                textcoords="offset points",
                ha="center",
                va="center",
                fontsize=8,
                bbox=dict(
                    boxstyle="round,pad=0.2",
                    facecolor="white",
                    edgecolor="none",
                    alpha=0.8
                )
            )

        # Display proxy values
        for x, y in zip(connections, proxy):

            plt.annotate(
                f"{y:.2f}",
                (x, y),
                xytext=label_positions[proxy_key],
                textcoords="offset points",
                ha="center",
                va="center",
                fontsize=8,
                bbox=dict(
                    boxstyle="round,pad=0.2",
                    facecolor="white",
                    edgecolor="none",
                    alpha=0.8
                )
            )

    plt.title(
        "Scenario 2: Average End-to-End Latency vs Concurrency",
        fontsize=13
    )

    plt.xlabel("Concurrent Connections")
    plt.ylabel("Average End-to-End Latency (ms)")

    plt.xticks([10, 20, 30, 40, 50])

    plt.legend(loc="upper left")
    plt.grid(True, alpha=0.25)

    plt.margins(x=0.08, y=0.18)

    plt.tight_layout()

    plt.savefig(
        os.path.join(RESULTS, "latency_vs_concurrency.png"),
        dpi=200,
        bbox_inches="tight"
    )

    plt.close()


# Main program: Generate both charts
if __name__ == "__main__":

    os.makedirs(RESULTS, exist_ok=True)

    plot_traffic_distribution()
    plot_latency_vs_concurrency()

    print("Both charts generated successfully.")
