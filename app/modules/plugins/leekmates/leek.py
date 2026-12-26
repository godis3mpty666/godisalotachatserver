from __future__ import annotations

"""Ein Lauch: Aussehen, geheime Werte, Beduerfnisse. Reine Rechenlogik ohne Chat und Overlay."""

import random
from typing import Any

STATS = ("power", "speed", "brain", "stink", "luck", "tough", "charm", "guts")
NEEDS = ("water", "food", "fun", "clean")
DECAY = {"water": 1.7, "food": 1.2, "fun": 1.0, "clean": 0.7}  # Punkte pro Minute
FEELING = {"water": "thirsty", "food": "hungry", "fun": "bored", "clean": "dirty"}
CURE = {"water": "water", "food": "feed", "fun": "pet", "clean": "wash"}  # Beduerfnis -> Aktion
STAGES = (("seed", 0), ("sprout", 20), ("baby", 60), ("adult", 160))
LOW = 40  # darunter fehlt ihm etwas
WISH_XP = 15  # so viel bringt ein erfuellter Wunsch
WISH_PACE = {"seed": 1, "sprout": 1, "baby": 2, "adult": 3}  # Vielfaches der eingestellten Wunschpause

COLORS = {"classic": 24, "lime": 14, "mint": 13, "purple": 12, "redhot": 10, "blue": 11, "pink": 10, "zombie": 5, "shadow": 3, "gold": 2}
SHAPES = ("straight", "chubby", "slim", "pear", "bendy", "hourglass")
LEAVES = ("roll", "fan", "spiky", "palm", "mohawk", "pigtails", "cut", "curl", "messy")
EYES = ("dots", "big", "goggle", "cool", "star", "cyclops", "lashes", "angry", "three", "crosseyed", "hypno", "cat")
MOUTHS = ("grin", "laugh", "smirk", "kiss", "ooh", "bucktooth", "fangs", "braces", "goldtooth", "whistle", "flat", "smile")
FACES = ("blush", "freckles", "moustache", "scar", "plaster", "eyepatch", "goatee", "warpaint", "piercing", "monocle", "dimples")
# Aussehen je Wert: wenig, mittel, viel ("" = nichts zu sehen)
SIGNS = {"power": ("noodle", "normal", "muscle"), "speed": ("stubby", "normal", "racer"), "brain": ("", "glasses", "genius"),
         "stink": ("", "light", "heavy"), "luck": ("", "clover", "blessed"),
         "tough": ("", "belt", "armor"), "charm": ("", "bowtie", "rose"), "guts": ("", "headband", "hero")}
WEAK = {"brain": "dunce", "stink": "fresh", "luck": "jinx", "tough": "bandage", "charm": "pimples", "guts": "scared"}  # manche Schwaechen sieht man


def new(rng: random.Random) -> dict[str, Any]:
    stats = {s: rng.randint(8, 42) for s in STATS}
    for talent in rng.sample(STATS, 2):  # zwei Talente hat jeder
        stats[talent] = rng.randint(50, 68)
    return {
        "look": {"color": rng.choices(list(COLORS), list(COLORS.values()))[0], "shape": rng.choice(SHAPES), "leaf": rng.choice(LEAVES),
                 "eyes": rng.choice(EYES), "mouth": rng.choice(MOUTHS), "face": rng.choice(FACES) if rng.random() < .45 else ""},
        "stats": stats,
        "blur": {s: rng.randint(-9, 9) for s in STATS},  # das Aussehen verraet die Werte nur ungefaehr
        "bluff": rng.choice(STATS) if rng.random() < .4 else "",
        "shows_weakness": [s for s in WEAK if rng.random() < .4],
        "needs": {"water": 45, "food": 50, "fun": 55, "clean": 60},
        "xp": 0,
    }


def upgrade(leek: dict[str, Any], rng: random.Random) -> bool:
    """Lauchen aus aelteren Fassungen fehlende Werte geben."""
    missing = [s for s in STATS if s not in leek["stats"]]
    for s in missing:
        leek["stats"][s], leek["blur"][s] = rng.randint(8, 42), rng.randint(-9, 9)
        if s in WEAK and rng.random() < .4:
            leek["shows_weakness"].append(s)
    if missing:
        leek["stats"][rng.choice(missing)] = rng.randint(50, 68)
    return bool(missing)


def stage(leek: dict[str, Any]) -> str:
    return [name for name, xp in STAGES if leek["xp"] >= xp][-1]


def feelings(leek: dict[str, Any]) -> list[str]:
    """Beduerfnisse unter der Schmerzgrenze, das schlimmste zuerst."""
    return [n for n in sorted(NEEDS, key=lambda n: leek["needs"][n]) if leek["needs"][n] < LOW]


def wish(leek: dict[str, Any], rng: random.Random) -> str:
    """Neuer Wunsch: das Schlimmste zuerst, sonst irgendetwas anderes als beim letzten Mal."""
    need = (feelings(leek) or [rng.choice([n for n in NEEDS if n != leek.get("last_wish")])])[0]
    leek["needs"][need] = min(leek["needs"][need], 28.0)
    leek["last_wish"] = need
    return need


def to_go(leek: dict[str, Any]) -> tuple[str, int]:
    """Naechste Stufe und wie viele erfuellte Wuensche bis dahin, ("", 0) wenn ausgewachsen."""
    for name, xp in STAGES:
        if leek["xp"] < xp:
            return name, -(-(xp - leek["xp"]) // WISH_XP)
    return "", 0


def decay(leek: dict[str, Any], minutes: float) -> None:
    for need, rate in DECAY.items():
        leek["needs"][need] = max(0.0, leek["needs"][need] - rate * minutes)


def care(leek: dict[str, Any], need: str) -> bool:
    """Beduerfnis stillen. False, wenn er das gerade nicht braucht."""
    if leek["needs"][need] >= 85:
        return False
    leek["needs"][need] = min(100.0, leek["needs"][need] + 50)
    leek["xp"] += 10
    return True


def train(leek: dict[str, Any], stat: str, rng: random.Random) -> int:
    value = leek["stats"][stat]
    gain = max(1, round(rng.randint(3, 6) * (1 - value / 115))) if value < 100 else 0
    if min(leek["needs"].values()) < 20:
        gain = min(gain, 1)  # wer leidet, lernt schlecht
    leek["stats"][stat] = min(100, value + gain)
    for need, cost in (("water", 12), ("food", 10), ("clean", 8)):
        leek["needs"][need] = max(0.0, leek["needs"][need] - cost)
    leek["xp"] += 5
    return gain


def sign(leek: dict[str, Any], stat: str) -> str:
    seen = leek["stats"][stat] + leek["blur"][stat]
    level = 0 if seen < 36 else 1 if seen < 68 else 2
    if leek["bluff"] == stat and level < 2:
        return "fake"
    return WEAK[stat] if level == 0 and stat in leek["shows_weakness"] else SIGNS[stat][level]


def layers(leek: dict[str, Any]) -> list[str]:
    """Bildnamen (ohne .png) von hinten nach vorn."""
    look, needs, grown = leek["look"], leek["needs"], stage(leek)
    if grown in ("seed", "sprout"):
        return [f"stage-{grown}"]
    color, need = look["color"], (feelings(leek) or [""])[0]
    adult = grown == "adult"
    eyes, mouth = {"water": ("mood_sad", "mood_thirsty"), "food": ("mood_hungry", "mood_hungry"), "fun": ("mood_tired", "flat"),
                   "clean": ("mood_sad", "mood_sad")}.get(need, (look["eyes"], look["mouth"]))
    if min(needs.values()) < 8:
        eyes, mouth = "mood_cry", "mood_wail"
    wilted = min(needs["water"], needs["food"]) < 18
    out = [f"arms-{sign(leek, 'power') if adult else 'noodle'}-down-{color}", f"legs-{sign(leek, 'speed') if adult else 'stubby'}-{color}",
           f"body-{look['shape']}-{color}"]
    signs = {s: sign(leek, s) for s in STATS} if adult else {}
    if signs.get("guts") in ("hero", "fake"):
        out.insert(0, f"cape-{signs['guts']}")
    if signs.get("tough"):
        out.append(f"tough-{signs['tough']}")
    if needs["clean"] < 45:
        out.append("dirt-lots" if needs["clean"] < 22 else "dirt-little")
    out += [f"leaf-{'wilted' if wilted else look['leaf']}-{color}", f"eyes-{eyes}", f"mouth-{mouth}" if adult or need else "face-pacifier"]
    if not adult:
        return out
    if look["face"]:
        out.append(f"face-{look['face']}")
    return out + [f"{s}-{signs[s]}" for s in ("charm", "guts", "brain", "luck", "stink") if signs[s]]
