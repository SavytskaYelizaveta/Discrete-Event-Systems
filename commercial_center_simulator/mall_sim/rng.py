
import math
from statistics import NormalDist

A = 16807
M = 2 ** 31 - 1
STREAM_SPACING = 10_000_000
_STANDARD_NORMAL = NormalDist()


class RandomStream:
    def __init__(self, seed):
        self.state = seed % M or 1

    def uniform(self):
        self.state = (A * self.state) % M
        return self.state / M                      # always in (0, 1)

    def uniform_between(self, low, high):
        return low + (high - low) * self.uniform()

    def bernoulli(self, p):
        return self.uniform() < p

    def exponential(self, mean):
        # Inverse transform
        return -mean * math.log(1 - self.uniform())

    def erlang(self, k, mean):
        # Convolution: sum of k exponentials with mean mean/k
        return sum(self.exponential(mean / k) for _ in range(k))

    def lognormal(self, mean, sd):
        # Inverse transform, parametrized by the mean and standard deviation of the variable
        sigma2 = math.log(1 + (sd / mean) ** 2)
        mu = math.log(mean) - sigma2 / 2
        z = _STANDARD_NORMAL.inv_cdf(self.uniform())
        return math.exp(mu + math.sqrt(sigma2) * z)

    def geometric(self, p):
        # Number of trials until the first success (>= 1), inverse transform
        return max(1, math.ceil(math.log(1 - self.uniform()) / math.log(1 - p)))

    def choice(self, items, weights=None):
        # Discrete inverse transform
        if weights is None:
            weights = [1.0] * len(items)
        u = self.uniform() * sum(weights)
        cumulative = 0.0
        for item, w in zip(items, weights):
            cumulative += w
            if u <= cumulative:
                return item
        return items[-1]


def make_streams(seed, replication, names):
    streams = {}
    for i, name in enumerate(names):
        index = replication * len(names) + i
        if (index + 1) * STREAM_SPACING >= M - 1:
            raise ValueError("too many replications for the period of this LCG")
        start = (seed * pow(A, index * STREAM_SPACING, M)) % M
        streams[name] = RandomStream(start)
    return streams


def max_replications(number_of_streams):
    return (M - 1) // STREAM_SPACING // number_of_streams
