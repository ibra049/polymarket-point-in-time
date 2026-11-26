"""Shared FAIR test (PROTOCOL_A_v1 §2.6)."""
import numpy as np
from scipy.stats import norm


def pb_tail(cs, K):
    """exact Poisson-binomial p+ = P(X>=K), p- = P(X<=K) (n<=2000), else Edgeworth (§2.6)."""
    n = len(cs)
    if n <= 2000:
        pmf = np.zeros(n + 1); pmf[0] = 1.0
        for i, c in enumerate(cs):
            pmf[1:i + 2] = pmf[1:i + 2] * (1 - c) + pmf[0:i + 1] * c
            pmf[0] *= (1 - c)
        pp = float(np.sum(pmf[K:][::-1])); pm = float(np.sum(pmf[:K + 1]))
        return min(pp, 1.0), min(pm, 1.0)
    mu = cs.sum(); s2 = (cs * (1 - cs)).sum(); s = np.sqrt(s2)
    g = (cs * (1 - cs) * (1 - 2 * cs)).sum() / s ** 3
    G = lambda x: float(np.clip(norm.cdf(x) + g * (1 - x * x) * norm.pdf(x) / 6, 0, 1))
    return 1 - G((K - 0.5 - mu) / s), G((K + 0.5 - mu) / s)


