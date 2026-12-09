"""Risk measures for a discrete cost distribution, computed directly (Task 8).

These are the independent check on the optimization model's CVaR (Rockafellar-Uryasev), and they score
any plan's 30 scenario costs for every lambda at once.

For costs c_s with probabilities p_s and confidence level alpha:
    VaR_alpha   the smallest cost c with P(cost <= c) >= alpha
    CVaR_alpha  the expected cost in the worst (1 - alpha) of probability, counting part of a scenario
                when the tail boundary falls inside it:
                CVaR = min over eta of  eta + 1/(1 - alpha) x sum_s p_s max(c_s - eta, 0)
                and the minimum is reached at eta = VaR.
With 30 equally likely scenarios and alpha = 0.95 the tail holds 0.05 = 1.5 scenarios, so
CVaR = (worst + 0.5 x second worst) / 1.5.
"""

TOL = 1e-12


def var(costs, probs, alpha):
    pairs = sorted(zip(costs, probs))
    acc = 0.0
    for c, p in pairs:
        acc += p
        if acc >= alpha - TOL:
            return c
    return pairs[-1][0]


def cvar(costs, probs, alpha):
    """Average cost over the worst (1 - alpha) of probability."""
    if not 0 < alpha < 1:
        raise ValueError("alpha must lie strictly between 0 and 1")
    tail = 1.0 - alpha
    total = taken = 0.0
    for c, p in sorted(zip(costs, probs), reverse=True):
        take = min(p, tail - taken)
        if take <= 0:
            break
        total += take * c
        taken += take
    return total / tail


def tail_scenarios(ids, costs, probs, alpha):
    """Which scenarios make up the worst (1 - alpha) tail, and with what share of the tail's probability."""
    tail, taken, out = 1.0 - alpha, 0.0, []
    for i, c, p in sorted(zip(ids, costs, probs), key=lambda x: -x[1]):
        take = min(p, tail - taken)
        if take <= 0:
            break
        out.append((i, c, take / tail))
        taken += take
    return out


def ru_value(costs, probs, alpha, eta):
    """The Rockafellar-Uryasev function at a given eta; its minimum over eta is CVaR."""
    return eta + sum(p * max(c - eta, 0.0) for c, p in zip(costs, probs)) / (1.0 - alpha)
