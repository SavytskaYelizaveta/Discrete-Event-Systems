import random

MISSING = {frozenset(e) for e in [
    ((1, 1), (1, 2)), ((2, 0), (3, 0)), ((4, 4), (4, 5)),
    ((6, 2), (7, 2)), ((5, 6), (6, 6)), ((2, 5), (3, 5)),
    ((6, 4), (6, 5)), ((0, 6), (1, 6)),
]}
ONE_WAY = {frozenset((a, b)): (a, b) for a, b in [
    ((0, 1), (1, 1)), ((5, 1), (6, 1)), ((2, 1), (2, 2)),
    ((5, 2), (5, 3)), ((7, 6), (6, 6)), ((4, 1), (5, 1)),
    ((1, 6), (1, 5)), ((4, 7), (5, 7)), ((4, 6), (5, 6)),
]}
PARKING = [(1, 1), (5, 6), (6, 0), (0, 7), (2, 5),
           (1, 4), (4, 1), (6, 4), (7, 7)]
CENTRE = {(x, y) for x in range(2, 6) for y in (2, 3)} | {(2, 4), (3, 4), (4, 4)}
SCALES = {'main': 8., 'main_centre': 4., 'city_centre': 2., 'local': 4.}


def node_id(p):
    return f'n{p[0]}_{p[1]}'


def generate_network(seed=7, stand_capacity=12, width=8, height=8,
                     spacing_km=0.6, congestion=1.0, parking=None):
    
    from simulation.utils import CityGraph
    if (width, height) != (8, 8):
        raise ValueError('This city requires an 8 x 8 grid')
    if stand_capacity < 1:
        raise ValueError('Stand capacity must be positive')
    parking = list(PARKING if parking is None else parking)
    if len(set(parking)) != len(parking) or any(
            not isinstance(x, int) or not isinstance(y, int) or
            not 0 <= x < 8 or not 0 <= y < 8 for x, y in parking):
        raise ValueError('Taxi stands must have distinct valid grid coordinates')
    if not parking:
        raise ValueError('At least one taxi stand is required')
    rng = random.Random(seed)
    graph = CityGraph()
    graph.use_dynamic_traffic = True
    for x in range(8):
        for y in range(8):
            graph.add_node(node_id((x, y)), x, y)
    for x in range(8):
        for y in range(8):
            u = (x, y)
            for v in ((x + 1, y), (x, y + 1)):
                if max(v) >= 8:
                    continue
                key = frozenset((u, v))
                if key in MISSING:
                    continue
                is_main = (u[0] == v[0] == 3) or (u[1] == v[1] == 3)
                in_centre = u in CENTRE and v in CENTRE
                typ = ('main_centre' if is_main and in_centre else
                       'city_centre' if in_centre else 'main' if is_main else 'local')
                speed = {'main_centre': 30, 'city_centre': 15, 'main': 50}.get(typ)
                if speed is None:
                    speed = rng.choice([25, 30, 35])
                length = round(rng.uniform(0.3, 0.8), 2)
                directions = [ONE_WAY[key]] if key in ONE_WAY else [(u, v), (v, u)]
                for a, b in directions:
                    graph.add_edge(node_id(a), node_id(b), length,
                                   bidirectional=False, congestion=congestion,
                                   road_type=typ, in_city_centre=in_centre,
                                   free_flow_speed_kmh=speed,
                                   taxi_congestion_scale=SCALES[typ])
    stands = [(f'S{i}', node_id(coord), stand_capacity)
              for i, coord in enumerate(parking)]
    return graph, stands


if __name__ == '__main__':
    graph, stands = generate_network()
    print(f'Generated {len(graph.nodes)} nodes, '
          f'{sum(map(len, graph.adj.values()))} directed roads, '
          f'{len(stands)} taxi stands in memory')
