"""Platform-neutral character creation rules, shared by legacy and hosted adapters."""
from __future__ import annotations

import re

STATS = ("strength", "control", "endurance", "agility", "resolve", "tactics")
STAT_POOL = 20
STAT_MIN = 1
STAT_MAX = 8
HORSE_STATS = ("speed", "stamina", "power", "obedience", "courage")
HORSE_STAT_POOL = 24
HORSE_STAT_MIN = 1
HORSE_STAT_MAX = 10
NAME_RE = re.compile(r"^[A-Za-z0-9 _\-'.]{2,24}$")
BREED_RE = re.compile(r"^[A-Za-z0-9 _\-'.]{2,28}$")


def validate_text(value: str, regex: re.Pattern, field_name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} has invalid characters or length.")
    value = value.strip()
    if not regex.fullmatch(value):
        raise ValueError(f"{field_name} has invalid characters or length.")
    return value


def validate_name(name: str) -> str:
    return validate_text(name, NAME_RE, "Name")


def _validate_allocation(stats, keys, low, high, pool):
    if not isinstance(stats, dict) or set(stats) != set(keys):
        raise ValueError("Supply exactly the required attributes.")
    for stat, value in stats.items():
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{stat.title()} must be an integer between {low} and {high}.")
    if sum(stats.values()) != pool:
        raise ValueError(f"Stats must total {pool}.")


def validate_stats(stats):
    _validate_allocation(stats, STATS, STAT_MIN, STAT_MAX, STAT_POOL)


def validate_horse_stats(stats):
    _validate_allocation(stats, HORSE_STATS, HORSE_STAT_MIN, HORSE_STAT_MAX, HORSE_STAT_POOL)
