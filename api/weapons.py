"""
Static catalog of Albion weapons, roles, and item IDs.

Weapon icons are rendered via the official Albion CDN:
    https://albiononline.com{ITEM_ID}.png?size=64
"""

WEAPON_CATALOG = [
    {"name": "Heavy Mace", "role": "Tank", "item_id": "heavy-mace"},
    {"name": "Locus", "role": "Support", "item_id": "locus"},
    {"name": "Hallowfall", "role": "Damage Dealer", "item_id": "hallowfall"},
    {"name": "Permafrost", "role": "Defense", "item_id": "permafrost"},
    {"name": "Iron Sword", "role": "DPS", "item_id": "iron-sword"},
    {"name": "Arcane Bow", "role": "Ranged", "item_id": "arcane-bow"},
]

ROLE_LABELS = {
    "Tank": "Tank",
    "Support": "Support",
    "Damage Dealer": "DPS",
    "Defense": "Defense",
    "Ranged": "Ranged",
}


def get_item_id(weapon_name: str) -> str:
    """Return the canonical item_id for a weapon name (case-insensitive)."""
    entry = next((w for w in WEAPON_CATALOG if w["name"].lower() == weapon_name.lower()), None)
    if entry is None:
        return weapon_name.lower().replace("-", "")
    return entry["item_id"]
