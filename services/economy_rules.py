"""Existing progression catalogue and reward constants (unchanged values)."""
STARTER = {
    "lance": "lance_ash", "armour": "armour_mail", "barding": "barding_none",
    "helm": "helm_plain", "shield": "shield_kite", "saddle": "saddle_standard",
    "bridle": "bridle_simple", "shoes": "shoes_iron",
}
GOLD_PER_JOUST = 12
GOLD_WIN_BONUS = 8
GOLD_DRAW_BONUS = 4

# The first condition is required before the player can spend gold to obtain the item.
# Each item is deliberately a sidegrade; no item is simply superior in all conditions.
UNLOCKS = {
    "lance_oakbreaker": ("Oakbreaker Lance", "wins", 5, 110),
    "lance_windrunner": ("Windrunner Lance", "wind_wins", 3, 100),
    "armour_riveted": ("Riveted Mail", "jousts", 8, 105),
    "armour_duelist": ("Duelist's Harness", "unhorsings", 3, 110),
    "barding_runner": ("Runner's Barding", "no_barding_wins", 1, 95),
    "barding_marsh": ("Marsh Warden Barding", "frozen_survivals", 3, 95),
    "helm_watchful": ("Watchful Visor", "jousts", 5, 70),
    "shield_round": ("Round Guard Shield", "unhorsings", 2, 80),
    "saddle_charger": ("Charger Saddle", "wins", 4, 80),
    "bridle_training": ("Training Bridle", "jousts", 6, 65),
    "shoes_grip": ("Grip Horseshoes", "mud_wins", 2, 75),
}

STANDARDS = {
    "none": ("No Standard", "jousts", 0),
    "royal": ("Royal Standard", "wins", 5),
    "frost": ("Frost Pennant", "frozen_survivals", 3),
    "mud": ("Mud Banner", "mud_wins", 3),
}

TIERS = ((100, "Legend of the Lists"), (60, "Grand Champion"),
         (30, "Knight Errant"), (10, "Lancer"), (0, "Squire"))
