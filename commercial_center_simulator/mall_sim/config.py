# All parameters of the commercial complex model.
# Time unit: minutes. t = 0 is the opening time of the complex.
# Length unit: meters.

from dataclasses import dataclass, field

ZONE_KINDS = ("concourse", "supermarket", "shops", "food_court")


@dataclass
class Config:
    # ---------------- arrivals (non-stationary) ----------------
    opening_hour: int = 10
    # Cars per hour arriving in each hour after opening (Saturday profile, peak in the afternoon)
    hourly_arrivals: list = field(default_factory=lambda: [
        200, 350, 500, 600, 700, 900, 1000, 900, 700, 500, 300, 150])
    demand_scale: float = 1.0            # multiplies every hourly rate (scenario / sweep parameter)

    # ---------------- geometry ----------------
    # The building is a width x height rectangle split into nx x ny equal zones.
    # zone_types is given row by row, starting from the bottom row (y = 0).
    width: float = 400.0                 # 400 m x 200 m = 8 ha footprint (large regional mall)
    height: float = 200.0
    nx: int = 5
    ny: int = 2
    zone_types: list = field(default_factory=lambda: [
        "supermarket", "supermarket", "concourse", "shops", "shops",   # bottom row
        "shops", "shops", "food_court", "shops", "shops",              # top row
    ])
    walking_speed: float = 70.0          # m/min (about 1.2 m/s)
    parking_walk_min: float = 1.0        # walk between the car and the entrance [min]
    parking_walk_max: float = 4.0

    # ---------------- parking (outside) ----------------
    parking_stalls: int = 900
    outside_queue_capacity: int = 100    # cars that can wait on the access road
    balk_probability: float = 0.3        # fraction that leaves at once when parking is full
    mean_patience: float = 10.0          # waiting cars leave after an exponential patience [min]

    # ---------------- routing from the concourse ----------------
    profile_probabilities: dict = field(default_factory=lambda: {
        "supermarket": 0.5, "shops": 0.3, "food_court": 0.2})
    # Probability of going to the food court after shopping grows with the time already spent
    food_after_base: float = 0.10
    food_after_slope: float = 0.15       # per hour spent inside
    food_after_max: float = 0.60
    shops_after_food_probability: float = 0.25

    # ---------------- supermarket ----------------
    carts: int = 350                     # physical capacity of the supermarket
    shopping_time_mean: float = 45.0
    shopping_time_sd: float = 20.0
    checkouts: int = 28
    checkout_time_mean: float = 3.0
    checkout_erlang_k: int = 2

    # ---------------- specialty shops ----------------
    shop_capacity: int = 50              # people per shop zone; a full shop is skipped
    shops_geometric_p: float = 0.35      # number of shops visited ~ Geometric(p)
    shops_after_food_geometric_p: float = 0.6
    browse_time_mean: float = 20.0
    browse_time_sd: float = 12.0
    distance_scale: float = 120.0        # next shop chosen with weight exp(-distance / scale)

    # ---------------- food court ----------------
    food_counters: int = 12
    order_time_mean: float = 1.5
    order_erlang_k: int = 3
    tables: int = 150
    eating_time_mean: float = 30.0
    eating_time_sd: float = 12.0

    # ---------------- exit ----------------
    payment_machines: int = 10
    payment_time_mean: float = 0.4

    # ---------------- simulation ----------------
    seed: int = 12345

    @property
    def opening_minutes(self):
        return 60 * len(self.hourly_arrivals)

    def validate(self):
        if len(self.zone_types) != self.nx * self.ny:
            raise ValueError("zone_types must have nx * ny entries")
        for kind in self.zone_types:
            if kind not in ZONE_KINDS:
                raise ValueError(f"unknown zone type {kind!r}")
        for kind in ZONE_KINDS:
            if kind not in self.zone_types:
                raise ValueError(f"the layout needs at least one {kind!r} zone")
        if abs(sum(self.profile_probabilities.values()) - 1) > 1e-9:
            raise ValueError("profile probabilities must sum to 1")
        if max(self.hourly_arrivals) <= 0 or self.demand_scale <= 0:
            raise ValueError("at least one hourly arrival rate must be positive")
