"""Plot passenger arrivals, taxi availability, and dispatch queue WITHOUT congestion.

"""

import argparse
import csv
from datetime import datetime, timedelta
from pathlib import Path


def _state_name(value):
    return value.value if hasattr(value, "value") else str(value)


def reconstruct_queue_and_availability(sim):
    
    passenger_states = {pid: "new" for pid in sim.passengers}
    taxi_states = {tid: "idle" for tid in sim.taxis}
    waiting = 0
    available = len(taxi_states)
    trace = [(0.0, waiting, available)]
    last_time = None

    for entry in sim.metrics.event_log:
        action = entry.get("action")
        if action not in ("passenger_state_change", "taxi_state_change"):
            continue
        t = float(entry["time"])
        if last_time is not None and t > last_time + 1e-9:
            trace.append((last_time, waiting, available))

        entity_id = entry["entity"]
        new = _state_name(entry["new_state"])
        if action == "passenger_state_change":
            old = passenger_states[entity_id]
            if old == "waiting":
                waiting -= 1
            if new == "waiting":
                waiting += 1
            passenger_states[entity_id] = new
        else:
            old = taxi_states[entity_id]
            if old == "idle":
                available -= 1
            if new == "idle":
                available += 1
            taxi_states[entity_id] = new
        last_time = t

        if waiting < 0 or not 0 <= available <= len(taxi_states):
            raise AssertionError("Invalid passenger or taxi state in event log")

    if last_time is not None:
        trace.append((last_time, waiting, available))
    trace.append((float(sim.horizon), waiting, available))

    
    result = []
    for row in trace:
        if result and abs(result[-1][0] - row[0]) < 1e-9:
            result[-1] = row
        else:
            result.append(row)
    return result


def save_plots(sim, output, start_datetime, bin_minutes=60):
    import matplotlib.pyplot as plt

    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    horizon = float(sim.horizon)
    if bin_minutes <= 0:
        raise ValueError("bin-minutes must be greater than zero")

    import math
    count = max(1, math.ceil(horizon / bin_minutes))
    arrivals = [0] * count
    for passenger in sim.passengers.values():
        t = float(passenger.requested_at)
        if 0 <= t < horizon:
            arrivals[min(int(t // bin_minutes), count - 1)] += 1
    centres = [(i + 0.5) * bin_minutes for i in range(count)]

    trace = reconstruct_queue_and_availability(sim)
    minutes = [row[0] for row in trace]
    queued = [row[1] for row in trace]
    idle = [row[2] for row in trace]

    fig, axes = plt.subplots(3, 1, figsize=(12, 10), sharex=True,
                             constrained_layout=True)
    axes[0].bar(centres, arrivals, width=0.88 * bin_minutes, color="tab:blue")
    axes[0].set_ylabel(f"Requests / {bin_minutes:g} min")
    axes[0].set_title("Actual passenger arrivals (app + stand passengers)")

    axes[1].step(minutes, idle, where="post", color="tab:green")
    axes[1].set_ylabel("Available taxis")
    axes[1].set_ylim(0, len(sim.taxis) + 1)
    axes[1].set_title("Taxis available for dispatch (including return trips)")

    axes[2].step(minutes, queued, where="post", color="tab:red")
    axes[2].set_ylabel("Passengers queued")
    axes[2].set_ylim(bottom=0)
    axes[2].set_xlabel("Simulation clock time")
    axes[2].set_title("Passengers waiting for ASSIGNMENT (not already assigned)")

    start = datetime.fromisoformat(start_datetime)
    ticks = list(range(0, int(horizon) + 1, 120))
    if not ticks or ticks[-1] != horizon:
        ticks.append(horizon)
    axes[2].set_xticks(ticks)
    axes[2].set_xticklabels([
        (start + timedelta(minutes=float(t))).strftime("%H:%M") for t in ticks
    ])
    axes[2].set_xlim(0, horizon)
    for ax in axes:
        ax.grid(alpha=0.2)
    fig.suptitle("Passenger arrivals, taxi availability and queue — NO CONGESTION",
                 fontsize=15)

    png = output / "arrivals_taxi_availability_queue_no_congestion.png"
    fig.savefig(png, dpi=170)
    plt.close(fig)

    trace_file = output / "taxi_queue_trace_no_congestion.csv"
    with trace_file.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["minute", "waiting_for_assignment", "available_idle_taxis"])
        writer.writerows(trace)

    arrivals_file = output / "arrivals_by_interval_no_congestion.csv"
    with arrivals_file.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["start_minute", "end_minute", "requests"])
        for i, n in enumerate(arrivals):
            writer.writerow([i * bin_minutes,
                             min((i + 1) * bin_minutes, horizon), n])
    return png, trace_file, arrivals_file, trace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--horizon", type=float, default=180)
    parser.add_argument("--taxis", type=int, default=20)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--bin-minutes", type=int, default=60)
    parser.add_argument("--start-datetime", default="2026-10-30T08:00:00")
    parser.add_argument("--output", default="results/queue_no_congestion")
    args = parser.parse_args()

    from main import run
    sim, summary = run(taxis=args.taxis, horizon=args.horizon,
                       seed=args.seed, start_datetime=args.start_datetime,
                       output=args.output,
                       congestion=False)  # Always disable congestion.
    png, trace_csv, arrivals_csv, trace = save_plots(
        sim, args.output, args.start_datetime, args.bin_minutes)
    print("Congestion: OFF")
    print("Saved:", png)
    print("Saved:", trace_csv)
    print("Saved:", arrivals_csv)
    print("Requests:", summary["requests"], "Completed:", summary["completed"])
    print("Maximum assignment queue:", max(row[1] for row in trace))
    print("Minimum available taxis:", min(row[2] for row in trace))


if __name__ == "__main__":
    main()
