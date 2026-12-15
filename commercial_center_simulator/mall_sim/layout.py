# Geometry of the complex: a width x height rectangle split into nx x ny equal zones.

from dataclasses import dataclass


@dataclass
class Zone:
    id: int
    kind: str
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def center(self):
        return ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)


class MallLayout:
    def __init__(self, cfg):
        self.width = cfg.width
        self.height = cfg.height
        self.walking_speed = cfg.walking_speed
        zone_width = cfg.width / cfg.nx
        zone_height = cfg.height / cfg.ny

        self.zones = []
        for row in range(cfg.ny):
            for col in range(cfg.nx):
                zone_id = row * cfg.nx + col
                self.zones.append(Zone(zone_id, cfg.zone_types[zone_id],
                                       col * zone_width, row * zone_height,
                                       (col + 1) * zone_width, (row + 1) * zone_height))

        # Entrance and exit doors: middle of the bottom side of the (first) concourse zone,
        # facing the parking lot that lies outside, below the building.
        concourse = self.zones_of_kind("concourse")[0]
        self.entrance = (concourse.center[0], 0.0)

    def zones_of_kind(self, kind):
        return [z for z in self.zones if z.kind == kind]

    def random_point(self, zone, rng):
        return (rng.uniform_between(zone.x0, zone.x1), rng.uniform_between(zone.y0, zone.y1))

    @staticmethod
    def distance(p, q):
        # Walking along corridors: Manhattan distance
        return abs(p[0] - q[0]) + abs(p[1] - q[1])

    def walking_time(self, p, q):
        return self.distance(p, q) / self.walking_speed
