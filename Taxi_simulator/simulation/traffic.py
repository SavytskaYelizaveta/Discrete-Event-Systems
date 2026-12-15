
import math
from datetime import timedelta


def circular_peak(hour, peak_hour, duration):
    distance = abs(hour - peak_hour)
    distance = min(distance, 24.0 - distance)
    return math.exp(-0.5 * (distance / duration) ** 2)


def background_speed_factor(road_type, in_city_centre, current_time):
    hour = current_time.hour + current_time.minute / 60 + current_time.second / 3600
    weekend = current_time.weekday() >= 5
    morning = circular_peak(hour, 8., 1.5)
    evening = circular_peak(hour, 17.5, 1.8)
    midday = circular_peak(hour, 13., 2.5)
    if weekend:
        factor = (0.96 - 0.22 * midday - 0.18 * evening if in_city_centre
                  else 0.98 - 0.08 * morning - 0.10 * evening)
    else:
        factor = (0.98 - 0.30 * morning - 0.34 * evening - 0.12 * midday
                  if in_city_centre else 0.98 - 0.25 * morning - 0.28 * evening)
    if road_type in ('main', 'main_centre'):
        factor = 1.0 - 0.65 * (1.0 - factor)
    return max(0.40, min(1.0, factor))


def edge_speed(data, current_time, taxi_count=0, taxi_effect=0.0,
               use_congestion=True):
    speed = data['free_flow_speed_kmh']

    if not use_congestion:
        return speed

    background = background_speed_factor(
        data['road_type'],
        data['in_city_centre'],
        current_time
    )

    return max(1.0, speed * background / data['congestion'])
