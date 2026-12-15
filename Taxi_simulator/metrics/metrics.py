from dataclasses import dataclass, field
import csv
import json
from pathlib import Path

@dataclass
class Metrics:
    counters: dict = field(default_factory=lambda: {
        'requests': 0, 'app_requests': 0, 'stand_requests': 0,
        'assigned': 0, 'picked_up': 0, 'completed': 0, 'abandoned': 0,
        'return_trips': 0, 'rebalances': 0, 'unserved_at_end': 0})
    event_log: list = field(default_factory=list)
    # Taxi-minutes available for dispatch, integrated over simulated time.
    available_taxi_minutes: float = 0.0
    availability_last_time: float = 0.0
    availability_last_count: int | None = None

    def update_availability(self, time, taxis):
        time = float(time)
        if time < self.availability_last_time - 1e-9:
            raise ValueError('Taxi availability timestamps cannot go backwards')
        if self.availability_last_count is not None:
            duration = max(0.0, time - self.availability_last_time)
            self.available_taxi_minutes += duration * self.availability_last_count
        self.availability_last_time = time
        self.availability_last_count = sum(
            taxi.state == 'idle' for taxi in taxis.values()
        )

    def record(self, time, action, entity='', **fields):
        self.event_log.append({'time': round(time, 4), 'action': action, 'entity': entity, **fields})

    def summary(self, passengers, taxis, horizon):
        completed = [p for p in passengers.values() if p.dropped_off_at is not None]
        picked = [p for p in passengers.values() if p.picked_up_at is not None]
        waits = [p.picked_up_at - p.requested_at for p in picked]
        # Include valid zero-distance walks; exclude passengers who never walked
        # and requests scheduled beyond the horizon.
        walks = [p.walk_duration_minutes for p in passengers.values()
                 if getattr(p, 'walk_duration_minutes', None) is not None
                 and p.requested_at <= horizon]
        return {**self.counters,
                'simulation_minutes': horizon,
                'mean_wait_minutes': round(sum(waits) / len(waits), 3) if waits else None,
                'mean_walking_minutes': round(sum(walks) / len(walks), 3) if walks else None,
                'mean_taxi_availability_rate': round(self.available_taxi_minutes / (len(taxis) * horizon), 4) if taxis and horizon else 0,
                'mean_ride_minutes': round(sum(p.dropped_off_at - p.picked_up_at for p in completed) / len(completed), 3) if completed else None,
                'total_distance_km': round(sum(t.distance_km for t in taxis.values()), 3),
                'mean_taxi_occupied_utilization': round(sum(t.occupied_minutes for t in taxis.values()) / (len(taxis) * horizon), 4) if taxis and horizon else 0,
                'fleet_size': len(taxis)}

    def save(self, output_dir, summary):
        output = Path(output_dir)
        output.mkdir(parents=True, exist_ok=True)
        with (output / 'summary.json').open('w') as fh:
            json.dump(summary, fh, indent=2)
        with (output / 'events.csv').open('w', newline='') as fh:
            writer = csv.DictWriter(fh, fieldnames=['time', 'action', 'entity', 'detail'], extrasaction='ignore')
            writer.writeheader()
            for row in self.event_log:
                writer.writerow({**row, 'detail': json.dumps({k: v for k, v in row.items() if k not in ('time', 'action', 'entity')})})
