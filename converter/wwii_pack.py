"""DCS types that only the paid WWII Assets Pack has (owner, 2026-12-28: not in our missions).

On a PC without the pack DCS leaves out such a static ("unknown static shape_name") and puts
another ship in place of such a ship. The list: the pydcs types whose model or encyclopedia
page is in Mods/tech/WWII Units and that no Lua file of the core game defines (the Bofors 40 mm,
the Flak 18 and the Bedford truck are in both, so they are fine).
"""

TYPES = frozenset({
    "B-17G", "Belgian gate", "C-47", "CCKW_353", "Centaur_IV", "Churchill_VII", "Concertina wire",
    "Cromwell_IV", "Czech hedgehogs 1", "Czech hedgehogs 2", "DRG_Class_86", "DR_50Ton_Flat_Wagon",
    "Daimler_AC", "Dragonteeth 1", "Dragonteeth 2", "Dragonteeth 3", "Dragonteeth 4", "Dragonteeth 5",
    "Elefant_SdKfz_184", "Fire Control Bunker", "Flakscheinwerfer_37", "Freya_Shelter_Brick",
    "Freya_Shelter_Concrete", "FuMG-401", "FuSe-65", "German_covered_wagon_G10", "German_tank_wagon",
    "Haystack 1", "Haystack 2", "Haystack 3", "Haystack 4", "Hemmkurvenhindernis", "Higgins_boat",
    "Horch_901_typ_40_kfz_21", "Jagdpanther_G1", "Ju-88A4", "Kubelwagen_82", "LST_Mk2", "LeFH_18-40-105",
    "Log posts 1", "Log posts 2", "Log posts 3", "Log ramps 1", "Log ramps 2", "Log ramps 3", "M10_GMC",
    "M12_GMC", "M1_37mm", "M2A1-105", "M30_CC", "M45_Quadmount", "M4A4_Sherman_FF", "M4_Tractor",
    "M8_Greyhound", "Maschinensatz_33", "Pak40", "QF_37_AA", "Schnellboot_type_S130", "Sd_Kfz_234_2_Puma",
    "Sd_Kfz_7", "Siegfried Line", "Stug_III", "Stug_IV", "Tetrahydra", "Tetrarch", "Tiger_I",
    "USS_Samuel_Chase", "Wespe124", "Willys_MB", "fire_control", "flak30", "flak36", "flak37", "flak38",
    "flak41", "soldier_wwii_br_01",
})
