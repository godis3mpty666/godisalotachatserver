from __future__ import annotations

"""Rechnet ein Lauchrennen komplett vor. Das Overlay spielt nur noch ab, so ist das Ergebnis ueberall gleich."""

from typing import Any

# Hindernis -> (Reaktion im Overlay, Verlust in Sekunden von/bis)
OBSTACLES = {
    "banana": ("slip", 1.3, 2.3), "cow": ("flat", 1.8, 3.0), "piano": ("flat", 2.0, 3.2), "toilet": ("hop", 1.4, 2.6),
    "duck": ("dizzy", 1.0, 2.0), "pot": ("hop", 1.6, 2.8), "anvil": ("flat", 1.8, 2.8), "chicken": ("dizzy", 1.0, 1.9),
}


def simulate(rng: Any, count: int, seconds: float, chaos: float = 1.0) -> list[dict[str, Any]]:
    """Je Laeufer: kf = [[Zeit, Strecke 0..1], ...], hits = Hindernisse, boosts = Turbos, fin = Zielzeit."""
    runners = []
    for _ in range(count):
        amount = max(0, min(6, round(rng.uniform(1.2, 4.4) * chaos)))
        # Hindernisse gleichmaessig genug verteilen, damit sie sich nicht ueberlappen
        slots = sorted(rng.sample(range(7), amount))
        spots = {round(0.12 + s * 0.115 + rng.uniform(0, 0.05), 4): rng.choice(list(OBSTACLES)) for s in slots}
        points = sorted({0.0, 1.0, *spots, *(round(rng.uniform(0.04, 0.97), 4) for _ in range(7))})
        turbo = rng.randrange(1, len(points) - 1) if rng.random() < 0.55 else -1
        legs, dwell = [], {}
        for i, (a, b) in enumerate(zip(points, points[1:])):
            legs.append((b - a) / (rng.uniform(1.9, 2.5) if i == turbo else rng.uniform(0.65, 1.45)))
            if b in spots:
                dwell[b] = rng.uniform(*OBSTACLES[spots[b]][1:])
        target = seconds * rng.uniform(0.94, 1.12)
        scale = max(target - sum(dwell.values()), seconds * 0.45) / sum(legs)
        t, kf, hits, boosts = 0.0, [[0.0, 0.0]], [], []
        for i, (leg, p) in enumerate(zip(legs, points[1:])):
            if i == turbo:
                boosts.append([round(t, 3), round(t + leg * scale, 3)])
            t += leg * scale
            kf.append([round(t, 3), p])
            if p in dwell:
                kind = spots[p]
                hits.append({"t": round(t, 3), "d": round(dwell[p], 3), "p": p, "kind": kind, "how": OBSTACLES[kind][0]})
                t += dwell[p]
                kf.append([round(t, 3), p])
        runners.append({"kf": kf, "hits": hits, "boosts": boosts, "fin": kf[-1][0]})
    # Fotofinish entzerren, damit die Reihenfolge eindeutig ist
    last = 0.0
    for r in sorted(runners, key=lambda r: r["fin"]):
        r["fin"] = r["kf"][-1][0] = last = round(max(r["fin"], last + 0.12), 3)
    return runners


def ranking(runners: list[dict[str, Any]]) -> list[int]:
    return sorted(range(len(runners)), key=lambda i: runners[i]["fin"])
