"""
Static catalog of Albion weapons and render-API item identifiers.

Icons are rendered via the public Albion render API:
    https://render.albiononline.com/v1/item/{IDENTIFIER}.png?size=64
Identifiers are the tier-4 (T4_) item IDs; the render API serves the
base weapon art regardless of the tier a player actually wears.

Source: OpenAlbion API (api.openalbion.com/api/v3/weapons?tier=4).
Names are tier-less base weapon names, grouped by weapon line.
Off-hand items (OFF_*: shields, tomes, torches...) are excluded:
builds/comp slots are main/two-hand weapons.
"""

RENDER_API_BASE = "https://render.albiononline.com/v1/item"

WEAPON_CATALOG = [
    # Axe
    {"name": 'Battleaxe', "item_id": 'T4_MAIN_AXE'},
    {"name": 'Greataxe', "item_id": 'T4_2H_AXE'},
    {"name": 'Halberd', "item_id": 'T4_2H_HALBERD'},
    {"name": 'Carrioncaller', "item_id": 'T4_2H_HALBERD_MORGANA'},
    {"name": 'Infernal Scythe', "item_id": 'T4_2H_SCYTHE_HELL'},
    {"name": 'Bear Paws', "item_id": 'T4_2H_DUALAXE_KEEPER'},
    {"name": 'Realmbreaker', "item_id": 'T4_2H_AXE_AVALON'},
    {"name": 'Crystal Reaper', "item_id": 'T4_2H_SCYTHE_CRYSTAL'},
    # Sword
    {"name": 'Broadsword', "item_id": 'T4_MAIN_SWORD'},
    {"name": 'Claymore', "item_id": 'T4_2H_CLAYMORE'},
    {"name": 'Dual Swords', "item_id": 'T4_2H_DUALSWORD'},
    {"name": 'Clarent Blade', "item_id": 'T4_MAIN_SCIMITAR_MORGANA'},
    {"name": 'Carving Sword', "item_id": 'T4_2H_CLEAVER_HELL'},
    {"name": 'Galatine Pair', "item_id": 'T4_2H_DUALSCIMITAR_UNDEAD'},
    {"name": 'Kingmaker', "item_id": 'T4_2H_CLAYMORE_AVALON'},
    {"name": 'Infinity Blade', "item_id": 'T4_MAIN_SWORD_CRYSTAL'},
    # Mace
    {"name": 'Mace', "item_id": 'T4_MAIN_MACE'},
    {"name": 'Heavy Mace', "item_id": 'T4_2H_MACE'},
    {"name": 'Morning Star', "item_id": 'T4_2H_FLAIL'},
    {"name": 'Bedrock Mace', "item_id": 'T4_MAIN_ROCKMACE_KEEPER'},
    {"name": 'Incubus Mace', "item_id": 'T4_MAIN_MACE_HELL'},
    {"name": 'Camlann Mace', "item_id": 'T4_2H_MACE_MORGANA'},
    {"name": 'Oathkeepers', "item_id": 'T4_2H_DUALMACE_AVALON'},
    {"name": 'Dreadstorm Monarch', "item_id": 'T4_MAIN_MACE_CRYSTAL'},
    # Hammer
    {"name": 'Hammer', "item_id": 'T4_MAIN_HAMMER'},
    {"name": 'Great Hammer', "item_id": 'T4_2H_HAMMER'},
    {"name": 'Polehammer', "item_id": 'T4_2H_POLEHAMMER'},
    {"name": 'Tombhammer', "item_id": 'T4_2H_HAMMER_UNDEAD'},
    {"name": 'Forge Hammers', "item_id": 'T4_2H_DUALHAMMER_HELL'},
    {"name": 'Grovekeeper', "item_id": 'T4_2H_RAM_KEEPER'},
    {"name": 'Hand of Justice', "item_id": 'T4_2H_HAMMER_AVALON'},
    {"name": 'Truebolt Hammer', "item_id": 'T4_2H_HAMMER_CRYSTAL'},
    # Crossbow
    {"name": 'Crossbow', "item_id": 'T4_2H_CROSSBOW'},
    {"name": 'Light Crossbow', "item_id": 'T4_MAIN_1HCROSSBOW'},
    {"name": 'Heavy Crossbow', "item_id": 'T4_2H_CROSSBOWLARGE'},
    {"name": 'Weeping Repeater', "item_id": 'T4_2H_REPEATINGCROSSBOW_UNDEAD'},
    {"name": 'Boltcasters', "item_id": 'T4_2H_DUALCROSSBOW_HELL'},
    {"name": 'Siegebow', "item_id": 'T4_2H_CROSSBOWLARGE_MORGANA'},
    {"name": 'Energy Shaper', "item_id": 'T4_2H_CROSSBOW_CANNON_AVALON'},
    {"name": 'Arclight Blasters', "item_id": 'T4_2H_DUALCROSSBOW_CRYSTAL'},
    # War Gloves
    {"name": 'Battle Bracers', "item_id": 'T4_2H_KNUCKLES_SET2'},
    {"name": 'Spiked Gauntlets', "item_id": 'T4_2H_KNUCKLES_SET3'},
    {"name": 'Brawler Gloves', "item_id": 'T4_2H_KNUCKLES_SET1'},
    {"name": 'Ursine Maulers', "item_id": 'T4_2H_KNUCKLES_KEEPER'},
    {"name": 'Hellfire Hands', "item_id": 'T4_2H_KNUCKLES_HELL'},
    {"name": 'Ravenstrike Cestus', "item_id": 'T4_2H_KNUCKLES_MORGANA'},
    {"name": 'Fists of Avalon', "item_id": 'T4_2H_KNUCKLES_AVALON'},
    {"name": 'Black Hands', "item_id": 'T4_2H_IRONGAUNTLETS_HELL'},
    {"name": 'Forcepulse Bracers', "item_id": 'T4_2H_KNUCKLES_CRYSTAL'},
    # Bow
    {"name": 'Bow', "item_id": 'T4_2H_BOW'},
    {"name": 'Warbow', "item_id": 'T4_2H_WARBOW'},
    {"name": 'Longbow', "item_id": 'T4_2H_LONGBOW'},
    {"name": 'Whispering Bow', "item_id": 'T4_2H_LONGBOW_UNDEAD'},
    {"name": 'Wailing Bow', "item_id": 'T4_2H_BOW_HELL'},
    {"name": 'Bow of Badon', "item_id": 'T4_2H_BOW_KEEPER'},
    {"name": 'Mistpiercer', "item_id": 'T4_2H_BOW_AVALON'},
    {"name": 'Skystrider Bow', "item_id": 'T4_2H_BOW_CRYSTAL'},
    # Spear
    {"name": 'Spear', "item_id": 'T4_MAIN_SPEAR'},
    {"name": 'Glaive', "item_id": 'T4_2H_GLAIVE'},
    {"name": 'Pike', "item_id": 'T4_2H_SPEAR'},
    {"name": 'Heron Spear', "item_id": 'T4_MAIN_SPEAR_KEEPER'},
    {"name": 'Spirithunter', "item_id": 'T4_2H_HARPOON_HELL'},
    {"name": 'Trinity Spear', "item_id": 'T4_2H_TRIDENT_UNDEAD'},
    {"name": 'Daybreaker', "item_id": 'T4_MAIN_SPEAR_LANCE_AVALON'},
    {"name": 'Rift Glaive', "item_id": 'T4_2H_GLAIVE_CRYSTAL'},
    # Nature Staff
    {"name": 'Nature Staff', "item_id": 'T4_MAIN_NATURESTAFF'},
    {"name": 'Wild Staff', "item_id": 'T4_2H_WILDSTAFF'},
    {"name": 'Great Nature Staff', "item_id": 'T4_2H_NATURESTAFF'},
    {"name": 'Druidic Staff', "item_id": 'T4_MAIN_NATURESTAFF_KEEPER'},
    {"name": 'Blight Staff', "item_id": 'T4_2H_NATURESTAFF_HELL'},
    {"name": 'Rampant Staff', "item_id": 'T4_2H_NATURESTAFF_KEEPER'},
    {"name": 'Ironroot Staff', "item_id": 'T4_MAIN_NATURESTAFF_AVALON'},
    {"name": 'Forgebark Staff', "item_id": 'T4_MAIN_NATURESTAFF_CRYSTAL'},
    # Dagger
    {"name": 'Dagger', "item_id": 'T4_MAIN_DAGGER'},
    {"name": 'Dagger Pair', "item_id": 'T4_2H_DAGGERPAIR'},
    {"name": 'Claws', "item_id": 'T4_2H_CLAWPAIR'},
    {"name": 'Bloodletter', "item_id": 'T4_MAIN_RAPIER_MORGANA'},
    {"name": 'Demonfang', "item_id": 'T4_MAIN_DAGGER_HELL'},
    {"name": 'Deathgivers', "item_id": 'T4_2H_DUALSICKLE_UNDEAD'},
    {"name": 'Bridled Fury', "item_id": 'T4_2H_DAGGER_KATAR_AVALON'},
    {"name": 'Twin Slayers', "item_id": 'T4_2H_DAGGERPAIR_CRYSTAL'},
    # Quarterstaff
    {"name": 'Double Bladed Staff', "item_id": 'T4_2H_DOUBLEBLADEDSTAFF'},
    {"name": 'Quarterstaff', "item_id": 'T4_2H_QUARTERSTAFF'},
    {"name": 'Iron-clad Staff', "item_id": 'T4_2H_IRONCLADEDSTAFF'},
    {"name": 'Black Monk Staff', "item_id": 'T4_2H_COMBATSTAFF_MORGANA'},
    {"name": 'Soulscythe', "item_id": 'T4_2H_TWINSCYTHE_HELL'},
    {"name": 'Staff of Balance', "item_id": 'T4_2H_ROCKSTAFF_KEEPER'},
    {"name": 'Grailseeker', "item_id": 'T4_2H_QUARTERSTAFF_AVALON'},
    {"name": 'Phantom Twinblade', "item_id": 'T4_2H_DOUBLEBLADEDSTAFF_CRYSTAL'},
    # Fire Staff
    {"name": 'Fire Staff', "item_id": 'T4_MAIN_FIRESTAFF'},
    {"name": 'Great Fire Staff', "item_id": 'T4_2H_FIRESTAFF'},
    {"name": 'Infernal Staff', "item_id": 'T4_2H_INFERNOSTAFF'},
    {"name": 'Wildfire Staff', "item_id": 'T4_MAIN_FIRESTAFF_KEEPER'},
    {"name": 'Brimstone Staff', "item_id": 'T4_2H_FIRESTAFF_HELL'},
    {"name": 'Blazing Staff', "item_id": 'T4_2H_INFERNOSTAFF_MORGANA'},
    {"name": 'Dawnsong', "item_id": 'T4_2H_FIRE_RINGPAIR_AVALON'},
    {"name": 'Flamewalker Staff', "item_id": 'T4_MAIN_FIRESTAFF_CRYSTAL'},
    # Holy Staff
    {"name": 'Great Holy Staff', "item_id": 'T4_2H_HOLYSTAFF'},
    {"name": 'Divine Staff', "item_id": 'T4_2H_DIVINESTAFF'},
    {"name": 'Holy Staff', "item_id": 'T4_MAIN_HOLYSTAFF'},
    {"name": 'Lifetouch Staff', "item_id": 'T4_MAIN_HOLYSTAFF_MORGANA'},
    {"name": 'Fallen Staff', "item_id": 'T4_2H_HOLYSTAFF_HELL'},
    {"name": 'Redemption Staff', "item_id": 'T4_2H_HOLYSTAFF_UNDEAD'},
    {"name": 'Hallowfall', "item_id": 'T4_MAIN_HOLYSTAFF_AVALON'},
    {"name": 'Exalted Staff', "item_id": 'T4_2H_HOLYSTAFF_CRYSTAL'},
    # Arcane Staff
    {"name": 'Great Arcane Staff', "item_id": 'T4_2H_ARCANESTAFF'},
    {"name": 'Enigmatic Staff', "item_id": 'T4_2H_ENIGMATICSTAFF'},
    {"name": 'Arcane Staff', "item_id": 'T4_MAIN_ARCANESTAFF'},
    {"name": 'Witchwork Staff', "item_id": 'T4_MAIN_ARCANESTAFF_UNDEAD'},
    {"name": 'Occult Staff', "item_id": 'T4_2H_ARCANESTAFF_HELL'},
    {"name": 'Malevolent Locus', "item_id": 'T4_2H_ENIGMATICORB_MORGANA'},
    {"name": 'Evensong', "item_id": 'T4_2H_ARCANE_RINGPAIR_AVALON'},
    {"name": 'Astral Staff', "item_id": 'T4_2H_ARCANESTAFF_CRYSTAL'},
    # Frost Staff
    {"name": 'Glacial Staff', "item_id": 'T4_2H_GLACIALSTAFF'},
    {"name": 'Great Frost Staff', "item_id": 'T4_2H_FROSTSTAFF'},
    {"name": 'Frost Staff', "item_id": 'T4_MAIN_FROSTSTAFF'},
    {"name": 'Hoarfrost Staff', "item_id": 'T4_MAIN_FROSTSTAFF_KEEPER'},
    {"name": 'Icicle Staff', "item_id": 'T4_2H_ICEGAUNTLETS_HELL'},
    {"name": 'Permafrost Prism', "item_id": 'T4_2H_ICECRYSTAL_UNDEAD'},
    {"name": 'Chillhowl', "item_id": 'T4_MAIN_FROSTSTAFF_AVALON'},
    {"name": 'Arctic Staff', "item_id": 'T4_2H_FROSTSTAFF_CRYSTAL'},
    # Cursed Staff
    {"name": 'Great Cursed Staff', "item_id": 'T4_2H_CURSEDSTAFF'},
    {"name": 'Demonic Staff', "item_id": 'T4_2H_DEMONICSTAFF'},
    {"name": 'Cursed Staff', "item_id": 'T4_MAIN_CURSEDSTAFF'},
    {"name": 'Lifecurse Staff', "item_id": 'T4_MAIN_CURSEDSTAFF_UNDEAD'},
    {"name": 'Cursed Skull', "item_id": 'T4_2H_SKULLORB_HELL'},
    {"name": 'Damnation Staff', "item_id": 'T4_2H_CURSEDSTAFF_MORGANA'},
    {"name": 'Shadowcaller', "item_id": 'T4_MAIN_CURSEDSTAFF_AVALON'},
    {"name": 'Rotcaller Staff', "item_id": 'T4_MAIN_CURSEDSTAFF_CRYSTAL'},
    # Shapeshifter Staff
    {"name": 'Prowling Staff', "item_id": 'T4_2H_SHAPESHIFTER_SET1'},
    {"name": 'Rootbound Staff', "item_id": 'T4_2H_SHAPESHIFTER_SET2'},
    {"name": 'Primal Staff', "item_id": 'T4_2H_SHAPESHIFTER_SET3'},
    {"name": 'Bloodmoon Staff', "item_id": 'T4_2H_SHAPESHIFTER_MORGANA'},
    {"name": 'Hellspawn Staff', "item_id": 'T4_2H_SHAPESHIFTER_HELL'},
    {"name": 'Earthrune Staff', "item_id": 'T4_2H_SHAPESHIFTER_KEEPER'},
    {"name": 'Lightcaller', "item_id": 'T4_2H_SHAPESHIFTER_AVALON'},
    {"name": 'Stillgaze Staff', "item_id": 'T4_2H_SHAPESHIFTER_CRYSTAL'},
]


def render_icon_url(item_id: str) -> str:
    """Public render-API URL for an item identifier."""
    return f"{RENDER_API_BASE}/{item_id}.png?size=64"


# Names used by the earlier 6-weapon placeholder catalog, mapped to their
# real catalog entries so builds saved before the full catalog still render
# the correct icon (they will not pre-select in the dropdown until re-saved).
LEGACY_WEAPON_ALIASES = {
    "locus": "Malevolent Locus",
    "permafrost": "Permafrost Prism",
    "iron sword": "Broadsword",
}


def _canonical_name(weapon_name: str) -> str:
    return LEGACY_WEAPON_ALIASES.get(weapon_name.lower(), weapon_name)


def get_item_id(weapon_name: str) -> str:
    """Return the canonical item_id for a weapon name (case-insensitive)."""
    weapon_name = _canonical_name(weapon_name)
    entry = next((w for w in WEAPON_CATALOG if w["name"].lower() == weapon_name.lower()), None)
    if entry is None:
        return weapon_name.upper().replace(" ", "_")
    return entry["item_id"]


def get_weapon(weapon_name: str):
    """Return the catalog entry for a weapon name, or None."""
    weapon_name = _canonical_name(weapon_name)
    return next((w for w in WEAPON_CATALOG if w["name"].lower() == weapon_name.lower()), None)
