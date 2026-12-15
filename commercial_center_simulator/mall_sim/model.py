# The commercial complex as a network of finite-capacity stages.
#
#   arrival -> PARKING (stalls, outside queue, balking, reneging) -> concourse
#     -> supermarket: CARTS -> shopping -> CHECKOUTS
#     -> shops tour:  SHOP zones (skipped when full), next shop chosen by distance
#     -> food court:  COUNTERS -> order -> TABLES (counter stays BLOCKED until a table is free) -> eating
#   -> exit doors -> PAYMENT MACHINES -> walk to the car -> stall released, car leaves
#
# The car keeps its stall for the whole visit, so congestion inside the building
# propagates back to the parking lot and to the access road.

import math
from dataclasses import dataclass, field
from functools import partial

from .engine import Resource, Simulator, TimeSeries
from .layout import MallLayout
from .rng import make_streams

STREAM_NAMES = ("arrivals", "parking", "routing", "walking",
                "supermarket", "shops", "food", "exit")


@dataclass
class Visitor:
    id: int
    arrival: float
    status: str = "arriving"     # parking, waiting, inside, served, balked, reneged, lost
    found_parking_full: bool = False
    parked: float = math.nan
    entered: float = math.nan
    departure: float = math.nan
    profile: str = ""
    position: tuple = (0.0, 0.0)
    activities: list = field(default_factory=list)   # history of visited areas
    visited_shops: set = field(default_factory=set)
    shops_skipped: int = 0
    ate: bool = False
    order_done: float = math.nan
    blocked: bool = False            # found no free table after ordering
    blocked_time: float = 0.0

    @property
    def sojourn(self):
        return self.departure - self.arrival


class MallModel:
    def __init__(self, cfg, replication=0):
        cfg.validate()
        self.cfg = cfg
        self.sim = Simulator()
        self.rng = make_streams(cfg.seed, replication, STREAM_NAMES)
        self.layout = MallLayout(cfg)

        sim = self.sim
        self.parking = Resource(sim, "Parking stalls", cfg.parking_stalls)
        self.carts = Resource(sim, "Supermarket carts", cfg.carts)
        self.checkouts = Resource(sim, "Checkouts", cfg.checkouts)
        self.shops = {z.id: Resource(sim, f"Shop zone {z.id}", cfg.shop_capacity)
                      for z in self.layout.zones_of_kind("shops")}
        self.counters = Resource(sim, "Food counters", cfg.food_counters)
        self.tables = Resource(sim, "Food court tables", cfg.tables)
        self.payment = Resource(sim, "Payment machines", cfg.payment_machines)

        self.visitors = []
        self.visit_points = []      # (x, y, kind) of every activity, for the layout plot
        self.max_rate = cfg.demand_scale * max(cfg.hourly_arrivals) / 60
        self.present = 0            # visitors in the system (waiting outside or inside)
        self.present_ts = TimeSeries()

    def resources(self):
        return [self.parking, self.carts, self.checkouts, *self.shops.values(),
                self.counters, self.tables, self.payment]

    def run(self):
        self._schedule_next_arrival()
        self.sim.run()
        return self

    # ------------------------------------------------------------------ arrivals
    def arrival_rate(self, t):
        hour = int(t // 60)
        if hour >= len(self.cfg.hourly_arrivals):
            return 0.0
        return self.cfg.demand_scale * self.cfg.hourly_arrivals[hour] / 60   # cars per minute

    def _schedule_next_arrival(self):
        # Non-homogeneous Poisson process by thinning
        rng = self.rng["arrivals"]
        t = self.sim.now
        while True:
            t += rng.exponential(1 / self.max_rate)
            if t >= self.cfg.opening_minutes:
                return
            if rng.uniform() <= self.arrival_rate(t) / self.max_rate:
                self.sim.schedule_at(t, self._arrival)
                return

    def _arrival(self):
        v = Visitor(len(self.visitors), self.sim.now)
        self.visitors.append(v)
        self._change_present(+1)
        self._schedule_next_arrival()

        if not self.parking.is_full():
            v.status = "parking"
            self.parking.request(v, partial(self._parked, v))
            return

        v.found_parking_full = True
        rng = self.rng["parking"]
        if rng.bernoulli(self.cfg.balk_probability):
            self._lose(v, "balked")
        elif len(self.parking.queue) >= self.cfg.outside_queue_capacity:
            self._lose(v, "lost")
        else:
            v.status = "waiting"
            self.parking.request(v, partial(self._parked, v))
            self.sim.schedule(rng.exponential(self.cfg.mean_patience), self._renege, v)

    def _change_present(self, delta):
        self.present += delta
        self.present_ts.update(self.sim.now, self.present)

    def _lose(self, v, status):
        v.status = status
        v.departure = self.sim.now
        self._change_present(-1)

    def _renege(self, v):
        if v.status == "waiting":
            self.parking.cancel(v)
            self._lose(v, "reneged")

    def _parked(self, v):
        v.status = "inside"
        v.parked = self.sim.now
        walk = self.rng["walking"].uniform_between(self.cfg.parking_walk_min, self.cfg.parking_walk_max)
        self.sim.schedule(walk, self._enter, v)

    # ------------------------------------------------------------------ concourse
    def _enter(self, v):
        v.entered = self.sim.now
        v.position = self.layout.entrance
        profiles = list(self.cfg.profile_probabilities)
        v.profile = self.rng["routing"].choice(profiles, list(self.cfg.profile_probabilities.values()))

        if v.profile == "supermarket":
            self._supermarket(v, self._after_shopping)
        elif v.profile == "shops":
            n = self.rng["routing"].geometric(self.cfg.shops_geometric_p)
            self._shops_tour(v, n, self._after_shopping)
        else:
            self._food_court(v, self._after_food)

    def _after_shopping(self, v):
        # History dependence: the longer the visitor has been inside, the hungrier
        hours_inside = (self.sim.now - v.entered) / 60
        cfg = self.cfg
        p_food = min(cfg.food_after_max, cfg.food_after_base + cfg.food_after_slope * hours_inside)
        if self.rng["routing"].bernoulli(p_food):
            self._food_court(v, self._after_food)
        else:
            self._leave(v)

    def _after_food(self, v):
        if "shops" not in v.activities and self.rng["routing"].bernoulli(self.cfg.shops_after_food_probability):
            n = self.rng["routing"].geometric(self.cfg.shops_after_food_geometric_p)
            self._shops_tour(v, n, self._leave)
        else:
            self._leave(v)

    def _walk(self, v, target, then, *args):
        duration = self.layout.walking_time(v.position, target)
        v.position = target
        self.sim.schedule(duration, then, v, *args)

    def _start_activity(self, v, kind):
        v.activities.append(kind)
        self.visit_points.append((v.position[0], v.position[1], kind))

    # ------------------------------------------------------------------ supermarket
    def _supermarket(self, v, then):
        rng = self.rng["supermarket"]
        zone = rng.choice(self.layout.zones_of_kind("supermarket"))
        self._walk(v, self.layout.random_point(zone, rng), self._at_supermarket, then)

    def _at_supermarket(self, v, then):
        self.carts.request(v, partial(self._shop, v, then))

    def _shop(self, v, then):
        self._start_activity(v, "supermarket")
        cfg = self.cfg
        duration = self.rng["supermarket"].lognormal(cfg.shopping_time_mean, cfg.shopping_time_sd)
        self.sim.schedule(duration, self._go_to_checkout, v, then)

    def _go_to_checkout(self, v, then):
        self.checkouts.request(v, partial(self._checkout, v, then))

    def _checkout(self, v, then):
        cfg = self.cfg
        duration = self.rng["supermarket"].erlang(cfg.checkout_erlang_k, cfg.checkout_time_mean)
        self.sim.schedule(duration, self._leave_supermarket, v, then)

    def _leave_supermarket(self, v, then):
        self.checkouts.release()
        self.carts.release()
        then(v)

    # ------------------------------------------------------------------ specialty shops
    def _shops_tour(self, v, shops_left, then):
        candidates = [z for z in self.layout.zones_of_kind("shops") if z.id not in v.visited_shops]
        if shops_left <= 0 or not candidates:
            then(v)
            return
        rng = self.rng["shops"]
        # Nearby shops are more attractive; already visited shops are never chosen again
        weights = [math.exp(-self.layout.distance(v.position, z.center) / self.cfg.distance_scale)
                   for z in candidates]
        zone = rng.choice(candidates, weights)
        v.visited_shops.add(zone.id)
        self._walk(v, self.layout.random_point(zone, rng), self._at_shop, zone, shops_left, then)

    def _at_shop(self, v, zone, shops_left, then):
        shop = self.shops[zone.id]
        if shop.is_full():
            v.shops_skipped += 1
            self._shops_tour(v, shops_left - 1, then)
            return
        shop.request(v, partial(self._browse, v, zone, shops_left, then))

    def _browse(self, v, zone, shops_left, then):
        self._start_activity(v, "shops")
        cfg = self.cfg
        duration = self.rng["shops"].lognormal(cfg.browse_time_mean, cfg.browse_time_sd)
        self.sim.schedule(duration, self._leave_shop, v, zone, shops_left, then)

    def _leave_shop(self, v, zone, shops_left, then):
        self.shops[zone.id].release()
        self._shops_tour(v, shops_left - 1, then)

    # ------------------------------------------------------------------ food court
    def _food_court(self, v, then):
        rng = self.rng["food"]
        zone = rng.choice(self.layout.zones_of_kind("food_court"))
        self._walk(v, self.layout.random_point(zone, rng), self._at_food_court, then)

    def _at_food_court(self, v, then):
        self.counters.request(v, partial(self._order, v, then))

    def _order(self, v, then):
        self._start_activity(v, "food_court")
        v.ate = True
        cfg = self.cfg
        duration = self.rng["food"].erlang(cfg.order_erlang_k, cfg.order_time_mean)
        self.sim.schedule(duration, self._order_ready, v, then)

    def _order_ready(self, v, then):
        # Blocking after service: the customer keeps the counter until a table is free
        v.order_done = self.sim.now
        v.blocked = self.tables.is_full()
        if v.blocked:
            self.counters.change_blocked(+1)
        self.tables.request(v, partial(self._sit_down, v, then))

    def _sit_down(self, v, then):
        v.blocked_time = self.sim.now - v.order_done
        if v.blocked:
            self.counters.change_blocked(-1)
        self.counters.release()
        cfg = self.cfg
        duration = self.rng["food"].lognormal(cfg.eating_time_mean, cfg.eating_time_sd)
        self.sim.schedule(duration, self._finish_eating, v, then)

    def _finish_eating(self, v, then):
        self.tables.release()
        then(v)

    # ------------------------------------------------------------------ exit
    def _leave(self, v):
        self._walk(v, self.layout.entrance, self._at_payment)

    def _at_payment(self, v):
        self.payment.request(v, partial(self._pay, v))

    def _pay(self, v):
        self.sim.schedule(self.rng["exit"].exponential(self.cfg.payment_time_mean), self._walk_to_car, v)

    def _walk_to_car(self, v):
        self.payment.release()
        walk = self.rng["walking"].uniform_between(self.cfg.parking_walk_min, self.cfg.parking_walk_max)
        self.sim.schedule(walk, self._drive_away, v)

    def _drive_away(self, v):
        v.status = "served"
        v.departure = self.sim.now
        self._change_present(-1)
        self.parking.release()       # the stall goes to the first car waiting outside, if any
