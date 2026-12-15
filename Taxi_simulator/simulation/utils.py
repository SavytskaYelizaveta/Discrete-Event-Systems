
from collections import defaultdict
import heapq
import math
from datetime import datetime, timedelta
from .traffic import edge_speed

class CityGraph:
    def __init__(self):
        self.nodes = {}  # node-id -> (x, y), coordinates in km
        self.adj = defaultdict(list)  # directed arcs (neighbor, distance in km)
        self.congestion = {}  # directed road -> optional  multiplier
        self.road_data = {}  # directed edge -> road 
        self.traffic_start = datetime(2026, 10, 30, 8, 0)
        self.traffic_minutes = 0.0
        self.taxi_counts = {}  # optionally provided counts per directed edge
        self.taxi_effect = 0.35
        self.use_dynamic_traffic = False

    def add_node(self, node_id, x, y):
        self.nodes[str(node_id)] = (float(x), float(y))
        self.adj[str(node_id)]

    def add_edge(self, source, target, distance=None, bidirectional=True, congestion=1.0, road_type="local",
                 in_city_centre=False, free_flow_speed_kmh=30,
                 taxi_congestion_scale=4):
        source, target = str(source), str(target)
        if source not in self.nodes or target not in self.nodes:
            raise ValueError(f'Unknown edge endpoint: {source} -> {target}')
        if distance is None:
            a, b = self.nodes[source], self.nodes[target]
            distance = math.dist(a, b)
        distance = float(distance)
        if not math.isfinite(distance) or distance <= 0:
            raise ValueError('Edge distance must be positive')
        congestion = float(congestion)
        if not math.isfinite(congestion) or congestion < 1.0:
            raise ValueError("Congestion must be finite and at least 1.0")
        attrs = dict(road_type=road_type, in_city_centre=bool(in_city_centre),
                     free_flow_speed_kmh=float(free_flow_speed_kmh),
                     taxi_congestion_scale=float(taxi_congestion_scale),
                     congestion=congestion)
        self.congestion[(source, target)] = congestion
        self.road_data[(source, target)] = attrs
        self.adj[source].append((target, distance))
        if bidirectional:
            self.adj[target].append((source, distance))
            self.congestion[(target, source)] = congestion
            self.road_data[(target, source)] = dict(attrs)

    def shortest_path(self, source, target, by_time=False):
        """Dijkstra. Distance routing by default;
        """
        if source not in self.nodes or target not in self.nodes:
            raise ValueError('Unknown routing node')
        queue = [(0.0, source)]
        best, previous = {source: 0.0}, {}
        while queue:
            dist, u = heapq.heappop(queue)
            if dist > best[u] + 1e-9:
                continue
            if u == target:
                path = [u]
                while u in previous:
                    u = previous[u]
                    path.append(u)
                return dist, path[::-1]
            for v, weight in self.adj[u]:
                alt = dist + weight * (self.congestion[(u, v)] if by_time else 1.0)
                if alt < best.get(v, float('inf')):
                    best[v], previous[v] = alt, u
                    heapq.heappush(queue, (alt, v))
        return float('inf'), []

    def edge_distance(self, u, v):
        return min(distance for neighbor, distance in self.adj[u] if neighbor == v)

    def edge_minutes(self, u, v, speed_kmh, use_congestion=True):
        data = self.road_data[(u, v)]
        if not self.use_dynamic_traffic:
            factor = self.congestion[(u, v)] if use_congestion else 1.0
            return 60.0 * self.edge_distance(u, v) * factor / speed_kmh
        
        freeflow = data['free_flow_speed_kmh'] * speed_kmh / 30.0
        attrs = dict(data, free_flow_speed_kmh=freeflow)
        date_time = self.traffic_start + timedelta(minutes=self.traffic_minutes)
        speed = edge_speed(attrs, date_time,
                           taxi_count=self.taxi_counts.get((u, v), 0),
                           taxi_effect=self.taxi_effect,
                           use_congestion=use_congestion)
        return 60.0 * self.edge_distance(u, v) / speed

    def path_distance(self, path):
        return sum(self.edge_distance(u, v) for u, v in zip(path, path[1:]))

    def path_minutes(self, path, speed_kmh, use_congestion=True):
        return sum(self.edge_minutes(u, v, speed_kmh, use_congestion)
                   for u, v in zip(path, path[1:]))

    def route(self, source, target, speed_kmh, walking=False, use_congestion=True):
        """Always choose the shortest-DISTANCE path.

        Congestion only changes vehicle travel duration, not path selection.
        Pedestrian travel uses free-flow walking speed; 
        """
        _, path = self.shortest_path(source, target)
        if not path:
            return float('inf'), float('inf'), []
        distance = self.path_distance(path)
        duration = (60.0 * distance / speed_kmh if walking else
                    self.path_minutes(path, speed_kmh, use_congestion))
        return distance, duration, path
