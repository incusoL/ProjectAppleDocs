"""Domain models for Project Apple: gathering screens, minion optimization,
and personalized accessory/progression paths.

All prices and outputs are derived from the passed Desk/DB snapshot; missing
profile facts and unverified mechanics are labeled explicitly.
"""

from __future__ import annotations

from math import isfinite
from typing import Any


# (label, raw_id, enchanted_id, ratio, tool_or_gate, notes)
GATHER_MATERIALS: list[tuple[str, str, str, int, str, str]] = [
    (
        "Sand",
        "SAND",
        "ENCHANTED_SAND",
        160,
        "Gold Shovel (Eff V) • Desert Settlement",
        "Instant-mine baseline; check 160x vs Enchanted Glass.",
    ),
    (
        "Red Sand",
        "SAND:1",
        "ENCHANTED_RED_SAND",
        160,
        "Crimson Isle • Mage/Barbarian rep",
        "Requires Crimson Isle access; compare speed vs Sand.",
    ),
    (
        "Mycelium",
        "MYCEL",
        "ENCHANTED_MYCELIUM",
        160,
        "Crimson Isle • Mage rep",
        "Requires Crimson Isle access; verify spawn competition.",
    ),
    (
        "Cobblestone",
        "COBBLESTONE",
        "ENCHANTED_COBBLESTONE",
        160,
        "Island cobble gen / Dwarven",
        "Low attention on private island; check Personal Compactor.",
    ),
    (
        "Flint (from Gravel)",
        "FLINT",
        "ENCHANTED_FLINT",
        160,
        "Flint Shovel • Spider's Den",
        "Requires Flint Shovel for 100% flint conversion.",
    ),
    (
        "Ice",
        "ICE",
        "ENCHANTED_ICE",
        160,
        "Silk Touch • Jerry's Workshop",
        "Seasonal/Frost Walker; 9 Ice = 1 Packed Ice also exists.",
    ),
    (
        "Obsidian",
        "OBSIDIAN",
        "ENCHANTED_OBSIDIAN",
        160,
        "Breaking Power 4+ • The End",
        "Slower block break; higher unit value per drop.",
    ),
    (
        "End Stone",
        "ENDER_STONE",
        "ENCHANTED_ENDSTONE",
        160,
        "Pickaxe • The End",
        "Often NPC-backed (320/enchanted) when Bazaar bids dip.",
    ),
    (
        "Nether Quartz",
        "QUARTZ",
        "ENCHANTED_QUARTZ",
        160,
        "Crimson Isle / Minion",
        "Check Fortune multiplier and block density.",
    ),
    (
        "Glowstone Dust",
        "GLOWSTONE_DUST",
        "ENCHANTED_GLOWSTONE_DUST",
        160,
        "Crimson Isle",
        "Drops multiple dust per block; verify yield per break.",
    ),
    (
        "Sugar Cane",
        "SUGAR_CANE",
        "ENCHANTED_SUGAR",
        160,
        "Garden / Farm • Hoe",
        "Semi-AFK row farming; 2-3 drops per break.",
    ),
    (
        "Melon",
        "MELON",
        "ENCHANTED_MELON",
        160,
        "Garden / Farm • Melon Dicer",
        "Usually NPC-floor exit; verify Garden Fortune.",
    ),
    (
        "Cocoa Beans",
        "INK_SACK:3",
        "ENCHANTED_COCOA",
        160,
        "Garden / Farm • Cocoa Chopper",
        "Often near NPC floor (160/enchanted).",
    ),
    (
        "Pumpkin",
        "PUMPKIN",
        "ENCHANTED_PUMPKIN",
        160,
        "Garden / Farm • Pumpkin Dicer",
        "Compare Bazaar vs NPC (480/enchanted).",
    ),
    (
        "Cactus",
        "CACTUS",
        "ENCHANTED_CACTUS_GREEN",
        160,
        "Garden / Farm • Cactus Knife",
        "Requires smelting/Cactus Knife auto-smelt.",
    ),
]


def _sell_with_npc(desk: Any, item: str, qty: int) -> tuple[float, str]:
    """Return (net_proceeds, channel) for selling `qty` of `item`."""
    if qty <= 0:
        return 0.0, "NONE"
    floor = float(desk.npc.get(item, 0.0))
    levels = desk.books.get(item, [[], []])[0]
    remaining = qty
    bz_val = 0.0
    npc_used = False
    bz_used = False
    for price, units, _ in levels:
        take = min(remaining, units)
        net_unit = price * desk.tax
        if floor > net_unit:
            bz_val += take * floor
            npc_used = True
        else:
            bz_val += take * net_unit
            bz_used = True
        remaining -= take
        if remaining == 0:
            break
    if remaining > 0:
        bz_val += remaining * floor
        npc_used = True
    if bz_used and npc_used:
        channel = "BZ+NPC"
    elif bz_used:
        channel = "BZ"
    elif floor > 0:
        channel = "NPC"
    else:
        channel = "NO_BID"
    return bz_val, channel


def gathering_screen(
    desk: Any, qty: int = 5000, mins: float = 5.0
) -> list[dict[str, Any]]:
    """Evaluate low-effort gathering materials for `qty` raw items in `mins` minutes,
    plus a 5x volume sensitivity check and 2nd-stage compression note."""
    rows: list[dict[str, Any]] = []
    # Precompute 2nd-stage comparisons when available
    sand_320_val, _ = _sell_with_npc(desk, "ENCHANTED_SAND", 320)
    glass_2_val, _ = _sell_with_npc(desk, "ENCHANTED_GLASS", 2)
    ice_9_val, _ = _sell_with_npc(desk, "PACKED_ICE", 1)
    ice_raw9_val, _ = _sell_with_npc(desk, "ICE", 9)

    for label, raw_id, enc_id, ratio, gate, note in GATHER_MATERIALS:
        raw_val, raw_ch = _sell_with_npc(desk, raw_id, qty)
        enc_count, rem = divmod(qty, ratio)
        enc_part, enc_ch = _sell_with_npc(desk, enc_id, enc_count)
        rem_part, _ = _sell_with_npc(desk, raw_id, rem)
        comp_val = enc_part + rem_part
        if comp_val >= raw_val:
            best_val = comp_val
            best_mode = f"Compact ({enc_ch})"
        else:
            best_val = raw_val
            best_mode = f"Raw ({raw_ch})"

        # Volume sensitivity at 5x qty (e.g., 25k items for a longer session)
        q5 = qty * 5
        e5, r5 = divmod(q5, ratio)
        c5 = _sell_with_npc(desk, enc_id, e5)[0] + _sell_with_npc(desk, raw_id, r5)[0]
        raw5 = _sell_with_npc(desk, raw_id, q5)[0]
        best5 = max(c5, raw5)
        slip_pct = ((best5 / 5.0 - best_val) / best_val * 100.0) if best_val > 0 else 0.0

        alt_note = note
        if raw_id == "SAND":
            diff = sand_320_val - glass_2_val
            alt_note = f"320 E-Sand vs 2 E-Glass: {'keep Sand' if diff >= 0 else 'craft Glass'} (+{abs(diff):,.0f})."
        elif raw_id == "ICE":
            alt_note = f"9 Ice ({ice_raw9_val:.1f}) vs 1 Packed Ice ({ice_9_val:.1f}); check Enchanted Packed Ice."

        per_min = best_val / mins if mins > 0 else 0.0
        items_for_1m_hr = (1_000_000.0 * qty / (3600.0 * best_val)) if best_val > 0 else float("inf")
        rows.append(
            {
                "label": label,
                "raw_id": raw_id,
                "enc_id": enc_id,
                "raw_coins": raw_val,
                "compact_coins": comp_val,
                "best_coins": best_val,
                "best_mode": best_mode,
                "coins_per_min": per_min,
                "coins_5x_per_unit_qty": best5 / 5.0,
                "volume_slip_pct": slip_pct,
                "items_per_sec_1m_hr": items_for_1m_hr,
                "gate": gate,
                "note": alt_note,
            }
        )
    rows.sort(key=lambda r: r["best_coins"], reverse=True)
    return rows


MINION_FUELS: list[dict[str, Any]] = [
    {"id": "NONE", "label": "No fuel", "speed_bonus": 0.0, "multiplier": 1.0, "daily_cost": 0.0, "permanent": True},
    {"id": "CHARCOAL", "label": "Enchanted Charcoal (+20%)", "speed_bonus": 20.0, "multiplier": 1.20, "daily_cost": 0.0, "permanent": False},
    {"id": "LAVA", "label": "Enchanted Lava Bucket (+25%)", "speed_bonus": 25.0, "multiplier": 1.25, "daily_cost": 0.0, "permanent": True},
    {"id": "MAGMA", "label": "Magma Bucket (+30%)", "speed_bonus": 30.0, "multiplier": 1.30, "daily_cost": 0.0, "permanent": True},
    {"id": "PLASMA", "label": "Plasma Bucket (+35%)", "speed_bonus": 35.0, "multiplier": 1.35, "daily_cost": 0.0, "permanent": True},
    {"id": "EVERBURNING", "label": "Everburning Flame (+35% / +40% Combat)", "speed_bonus": 35.0, "multiplier": 1.35, "daily_cost": 0.0, "permanent": True},
]


def composter_screen(desk: Any) -> dict[str, Any]:
    """Model Garden Composter live cost & profit using cheapest OM and Fuel.

    Base: 4,000 OM + 2,000 Fuel -> 1 Compost every 10 min (6/h, 1.67h tank cap).
    Maxed: 3,000 OM + 1,500 Fuel -> avg 1.75 Compost every ~100s (63/h, 5h tank cap).
    """
    om_items = [
        ("ENCHANTED_BREAD", 60.0),
        ("BOX_OF_SEEDS", 25600.0),
        ("ENCHANTED_SEEDS", 160.0),
        ("SEEDS", 1.0),
        ("FLOWERING_BOUQUET", 6000.0),
        ("SQUASH", 10000.0),
        ("FERMENTO", 20000.0),
        ("ENCHANTED_HAY_BALE", 25600.0),
        ("ENCHANTED_BAKED_POTATO", 8448.0),
        ("POLISHED_PUMPKIN", 25600.0),
    ]
    fuel_items = [
        ("OIL_BARREL", 10000.0),
        ("VOLTA", 10000.0),
        ("SUNFLOWER_OIL", 20000.0),
    ]
    om_ranked = []
    for k, om in om_items:
        asks = desk.books.get(k, [[], []])[1]
        if asks and asks[0][0] >= 0.5:
            om_ranked.append((asks[0][0] * 4000.0 / om, k, asks[0][0], om))
    om_ranked.sort()

    fuel_ranked = []
    for k, fv in fuel_items:
        asks = desk.books.get(k, [[], []])[1]
        if asks and asks[0][0] >= 0.5:
            fuel_ranked.append((asks[0][0] * 2000.0 / fv, k, asks[0][0], fv))
    fuel_ranked.sort()

    comp_bids = desk.books.get("COMPOST", [[], []])[0]
    comp_asks = desk.books.get("COMPOST", [[], []])[1]
    bid_net = comp_bids[0][0] * desk.tax if comp_bids else 0.0
    ask_net = comp_asks[0][0] * desk.tax if comp_asks else 0.0
    best_om = om_ranked[0] if om_ranked else (0.0, "MISSING", 0.0, 1.0)
    best_fu = fuel_ranked[0] if fuel_ranked else (0.0, "MISSING", 0.0, 1.0)
    base_cost = best_om[0] + best_fu[0]
    base_profit = bid_net - base_cost
    max_profit = bid_net - 0.75 * base_cost
    return {
        "best_om": best_om[1],
        "best_om_cost_4k": best_om[0],
        "best_fuel": best_fu[1],
        "best_fuel_cost_2k": best_fu[0],
        "compost_bid_net": bid_net,
        "compost_ask_net": ask_net,
        "base_profit_each": base_profit,
        "base_profit_hr": base_profit * 6.0,
        "base_tank_hrs": 1.67,
        "max_profit_each": max_profit,
        "max_profit_hr": max_profit * 63.0,
        "max_cycle_5h": max_profit * 315.0,
        "om_options": [
            {"item": k, "ask": a, "cost_4k": c} for c, k, a, _ in om_ranked[:5]
        ],
        "fuel_options": [
            {"item": k, "ask": a, "cost_2k": c} for c, k, a, _ in fuel_ranked
        ],
    }


def minion_screen(
    desk: Any,
    count: int = 1,
    speed_bonus: float = 25.0,
    upgrade_cost: float = 1_000_000.0,
    base_daily: float = 30_000.0,
    hopper_rate: float = 0.70,
    unlock_cost: float = 0.0,
    include_hardware: bool = False,
    loaded: bool = False,
) -> list[dict[str, Any]]:
    """Independent daily scenarios with an empty inventory and sufficient storage.

    Harvest timings and engine mechanics: https://hypixelskyblock.minecraft.wiki/w/
    Lesser_Soulflow_Engine, Soulflow_Engine, Voidling_Minion, Snow_Minion.
    loaded changes only engine timing, an upper bound before cycle alignment.
    NPC capacity assumed available. Upgrade and baseline are per slot, unlock
    is a single fleet expense. Hardware includes ELB for the default +25%.
    For custom bonuses include fuel in upgrade_cost. No host or chest quote.
    """
    if (type(count) is not int or count < 1 or not 0 <= hopper_rate <= 1
            or not all(isfinite(v) and v >= 0 for v in
                       (speed_bonus, upgrade_cost, base_daily, unlock_cost))):
        raise ValueError("Invalid minion configuration")
    speed = 1 + speed_bonus / 100
    results = []

    def add(name, delay, output, hardware, quantity, days, note, hopper=False):
        parts = list(hardware)
        if speed_bonus == 25:
            parts.append("ENCHANTED_LAVA_BUCKET")
        elif speed_bonus:
            note += " Custom fuel excluded from hardware."
        hw = desk.price({k: count for k in parts}, 1) if include_hardware else 0
        capex = unlock_cost + count * upgrade_cost + hw
        gross = 0.0
        channels = set()
        missing = []
        for item, n in output.items():
            if not n:
                continue
            qty = n * count
            floor = desk.npc.get(item, 0)
            if hopper:
                gross += qty * floor * hopper_rate
                channels.add(f"Hopper {hopper_rate:.0%}")
                if not floor:
                    missing.append(item)
            else:
                proceeds, ch = _sell_with_npc(desk, item, qty)
                gross += proceeds
                if not floor and sum(r[1] for r in desk.books.get(item, [[]])[0]) < qty:
                    missing.append(item)
                    ch = "partial"
                channels.update(ch.split("+"))
        if missing:
            note += " Unpriced units valued at zero: " + ", ".join(missing) + "."
        if not isfinite(hw):
            note += " Insufficient hardware ask depth."
        gain = gross / count - base_daily
        results.append(dict(
            setup=name, delay_sec=delay, items_per_day=quantity,
            slot_daily=gross/count, fleet_daily=gross, gain_per_slot=gain,
            payback_days=capex/(gain*count) if gain > 0 and not missing else float("inf"),
            days_to_160_enc=days, exit="+".join(sorted(channels)), note=note,
            outputs=output, hardware=parts, fleet_hardware_cost=hw,
            fleet_capex=capex, unpriced=missing,
        ))

    def compact(out, raw, enc, n, ratio=160):
        out[enc], out[raw] = divmod(n, ratio)

    def host(name, delay, raw, enc, drops=1, ratio=160, spread=False, engine=False, note=""):
        cycles = int(43200 * speed / delay)
        units = cycles * drops // (2 if engine else 1)
        out = {}
        compact(out, raw, enc, units, ratio)
        parts = ["SUPER_COMPACTOR_3000"]
        if spread:
            parts.append("DIAMOND_SPREADING")
            compact(out, "DIAMOND", "ENCHANTED_DIAMOND", units // 10)
            note += " Diamond Spreading modeled at 10% of primary items."
        extra = 0
        if engine:
            parts.append("LESSER_SOULFLOW_ENGINE")
            timer = 180 if loaded else 185
            extra = 86400 // timer
            compact(out, "RAW_SOULFLOW", "SOULFLOW", extra)
            note += f" Eman II. {extra} raw/day at {timer}s. NO HOPPER. Overflow deletes Soulflow."
        days = 160 * ratio * (2 if engine else 1) * delay / (43200 * speed * drops)
        add(name, delay, out, parts, units + extra, days, note.strip())

    host("Sand IX (SC3000)", 16, "SAND", "ENCHANTED_SAND", note="Compare with glass before further compaction.")
    host("Sand XI (SC3000)", 13, "SAND", "ENCHANTED_SAND", note="Check upgrade cost vs IX.")
    host("Red Sand XI (SC3000)", 13, "SAND:1", "ENCHANTED_RED_SAND", note="Verify Barbarian reputation.")
    host("Mycelium XI (SC3000)", 13, "MYCEL", "ENCHANTED_MYCELIUM", note="Verify Mage reputation.")
    host("Cobblestone XI (SC3000)", 9, "COBBLESTONE", "ENCHANTED_COBBLESTONE")
    host("Snow XI (SC3000 + DiamSpread)", 6.5, "SNOW_BALL", "ENCHANTED_SNOW_BLOCK", 4, 640, True)
    host("Clay XI (SC3000 + DiamSpread)", 16, "CLAY_BALL", "ENCHANTED_CLAY_BALL", 4, 160, True)
    kills = int(43200 * speed / 12)
    add(f"Slime XI (Soil + {hopper_rate:.0%} Hopper)", 12,
        {"SLIME_BALL": 2*kills, "SULPHUR_ORE": kills, "CORRUPTED_FRAGMENT": kills},
        ["CORRUPT_SOIL", "ENCHANTED_HOPPER"], 2*kills, float("inf"),
        "Steady overflow with an already full inventory, offline. No Diamond Spreading.", True)
    host("Sand XI (SC3000 + Lesser Engine)", 13, "SAND", "ENCHANTED_SAND", engine=True)
    host("Snow XI (SC3000 + Lesser Engine)", 6.5, "SNOW_BALL", "ENCHANTED_SNOW_BLOCK",
         4, 640, engine=True, note="Engine displaces Diamond Spreading.")

    # Voidling bonus applies to Raw Soulflow, not to the host's action speed.
    kills = int(43200 * speed / 24)
    raw = (86400 // (90 if loaded else 105)) * 133 // 100
    out = {}
    compact(out, "RAW_SOULFLOW", "SOULFLOW", raw)
    compact(out, "OBSIDIAN", "ENCHANTED_OBSIDIAN", kills * 5 // 4)
    compact(out, "QUARTZ", "ENCHANTED_QUARTZ", kills // 5)
    out["ENCHANTED_ENDER_PEARL"] = kills // 3200
    add("Voidling XI (SC3000 + Full Engine)", 24, out,
        ["SUPER_COMPACTOR_3000", "SOULFLOW_ENGINE"], kills*5//4 + kills//5 + raw,
        25600*24/(43200*speed*1.25),
        f"Eman V. {raw} raw/day incl. +33% Voidling bonus. Expected drops rounded down. "
        "Host cost excluded unless entered. NO HOPPER.")
    return sorted(results, key=lambda r: r["slot_daily"], reverse=True)


def accessory_paths(desk: Any) -> list[dict[str, Any]]:
    """Personalized accessory and progression errands for Player / Apple.

    Historical baseline (Oct 17 Elite SkyBlock, STALE until verified):
    354 highest recorded MP, 59/70 bag slots occupied, Iron III met, F2 cleared.
    """

    def bz_cost(basket: dict[str, int]) -> float | None:
        val = desk.price(basket, 1)
        return val if isfinite(val) else None

    def ah_median(item_id):
        # Keep old checklist schema, never substitute ended medians for active BINs.
        return None, 0

    deletor_cost = None  # Lava Bucket is mandatory, the old two-input quote was partial.
    crest_cost = bz_cost({"GRIFFIN_FEATHER": 4, "ANCIENT_CLAW": 40})
    magnetic_cost = bz_cost({"ENCHANTED_REDSTONE_BLOCK": 4, "ENCHANTED_LAPIS_LAZULI_BLOCK": 3})
    emerald_tali_cost = bz_cost({"ENCHANTED_EMERALD": 18})
    emerald_ring_cost = bz_cost({"ENCHANTED_EMERALD": 82})  # 18 (Emerald Talisman) + 64 (Emerald Ring)
    vaccine_cost = bz_cost({"POISONOUS_POTATO": 9})
    day_crystal_cost = bz_cost({"ENCHANTED_QUARTZ": 4, "ENCHANTED_QUARTZ_BLOCK": 1})
    speed_tali_raw = bz_cost({"SUGAR_CANE": 108})
    speed_ring_cost = (
        (speed_tali_raw + (bz_cost({"ENCHANTED_SUGAR": 96}) or 0.0))
        if (speed_tali_raw is not None and bz_cost({"ENCHANTED_SUGAR": 96}) is not None)
        else bz_cost({"ENCHANTED_SUGAR": 96})
    )
    night_vision_cost = bz_cost({"ENCHANTED_BROWN_MUSHROOM": 4, "ENCHANTED_RED_MUSHROOM": 4})
    autostep_craft_cost = bz_cost({"ENCHANTED_COPPER_INGOT": 4})
    gobbler_craft_cost = bz_cost({"WITHER_CATALYST": 14, "DEVOURER": 1})

    scarf_med, scarf_n = ah_median("SCARF_STUDIES")
    jerry_med, jerry_n = ah_median("JERRY_TALISMAN_GREEN")
    autostep_med, autostep_n = ah_median("AUTOSTEP_TALISMAN")
    bait_art_med, bait_art_n = ah_median("BAIT_ARTIFACT")
    gobbler_med, gobbler_n = ah_median("CATACOMBS_GOBBLER")

    paths = [
        {
            "id": "A00_HASTE_CHECK",
            "name": "Verify Haste Ring vs Haste Artifact",
            "rarity": "Check",
            "mp": 0,
            "effort": "Trivial",
            "cost": 0.0,
            "source": "STALE Oct 17",
            "prereq": "Stale Oct 17 bag showed both equipped/stored",
            "acquisition": "Move Haste Ring out temporarily; check Maxwell MP before & after. Only same-family highest tier grants MP.",
        },
        {
            "id": "A01_DELETOR_4000",
            "name": "Personal Deletor 4000",
            "rarity": "Uncommon",
            "mp": 5,
            "effort": "Low",
            "cost": deletor_cost,
            "source": "Historical BZ",
            "prereq": "Iron III (met in Oct baseline) + 1 ordinary Lava Bucket (source unresolved)",
            "acquisition": "Craft 7 E-Cobblestone + 1 E-Iron + 1 Lava Bucket. Leave deletion list empty.",
        },
        {
            "id": "A02_VACCINE",
            "name": "Vaccine Talisman (if missing)",
            "rarity": "Common",
            "mp": 3,
            "effort": "Low",
            "cost": vaccine_cost,
            "source": "Historical BZ",
            "prereq": "Potato III",
            "acquisition": "Craft with 9 Poisonous Potatoes; verify not already in storage/bag.",
        },
        {
            "id": "A03_NIGHT_VISION",
            "name": "Night Vision Charm (if missing)",
            "rarity": "Common",
            "mp": 3,
            "effort": "Low",
            "cost": night_vision_cost,
            "source": "Historical BZ",
            "prereq": "Mushroom VII",
            "acquisition": "Craft 4 Enchanted Brown + 4 Enchanted Red Mushrooms; verify ownership first.",
        },
        {
            "id": "A04_EMERALD_RING",
            "name": "Emerald Ring / Magnetic Talisman",
            "rarity": "Uncommon",
            "mp": 5,
            "effort": "Low",
            "cost": emerald_ring_cost,
            "source": "Historical BZ (0.28)",
            "prereq": "Emerald V→VII (Magnetic: Redstone VIII)",
            "acquisition": (
                f"0.28 Emerald Ring: Emerald Talisman (18 E-Emerald, ~{emerald_tali_cost:,.0f}) + 64 E-Emerald. "
                if emerald_tali_cost is not None
                else "0.28 Emerald Ring: Emerald Talisman (18 E-Emerald) + 64 E-Emerald. "
            )
            + "Magnetic Talisman = 4 E-Redstone Block + 3 E-Lapis Block (~"
            + (f"{magnetic_cost:,.0f}" if magnetic_cost is not None else "?")
            + ").",
        },
        {
            "id": "A05_AUTOSTEP",
            "name": "Autostep Talisman (0.28 Copper IV)",
            "rarity": "Common",
            "mp": 3,
            "effort": "Low",
            "cost": autostep_craft_cost,
            "source": "Historical BZ (0.28)",
            "prereq": "Copper Ingot IV (0.28 Golemforge)",
            "acquisition": "Craft 4 E-Copper Ingot (do NOT overpay AH BIN"
            + (f" ~{autostep_med:,.0f}, n={autostep_n}" if autostep_med is not None else "")
            + "). Common (+3 MP) in items.json.",
        },
        {
            "id": "A06_SPEED_TALISMAN",
            "name": "Speed Ring (check if owned)",
            "rarity": "Uncommon",
            "mp": 5,
            "effort": "Low",
            "cost": speed_ring_cost,
            "source": "Historical BZ",
            "prereq": "Sugar Cane II→V (check if upgraded to Artifact)",
            "acquisition": "Craft Speed Talisman (108 Sugar Cane) + 96 Enchanted Sugar; confirm current tier in bag.",
        },
        {
            "id": "A07_BEASTMASTER",
            "name": "Beastmaster Crest (verify in-game)",
            "rarity": "Common+",
            "mp": 3,
            "effort": "Low",
            "cost": crest_cost,
            "source": "UNVERIFIED",
            "prereq": "Diana / Griffin Feathers + Milk Bucket",
            "acquisition": "Absent from API items.json & economy.db routes; verify recipe preview before buying 4 Griffin Feathers + 40 Ancient Claws.",
        },
        {
            "id": "A08_SCARF_STUDIES",
            "name": "Scarf's Studies",
            "rarity": "Rare",
            "mp": 8,
            "effort": "Low",
            "cost": scarf_med,
            "source": f"AH BIN (n={scarf_n})" if scarf_n else "BIN unavailable",
            "prereq": "F2 cleared (Oct baseline) — no new dungeon run needed",
            "acquisition": "Check clean Auction House BIN; verify Thesis/Grimoire not already owned first.",
        },
        {
            "id": "A09_GREEN_JERRY",
            "name": "Green Jerry Talisman",
            "rarity": "Uncommon",
            "mp": 5,
            "effort": "Low",
            "cost": jerry_med,
            "source": f"AH BIN (n={jerry_n})" if jerry_n else "BIN unavailable",
            "prereq": "None (AH BIN)",
            "acquisition": "Compare direct AH BIN against other missing Uncommons. Skip opening Jerry Boxes.",
        },
        {
            "id": "A10_BAIT_ARTIFACT",
            "name": "Bait Artifact (verify lower tiers)",
            "rarity": "Epic",
            "mp": 12,
            "effort": "Low",
            "cost": bait_art_med,
            "source": f"AH BIN (n={bait_art_n})" if bait_art_n else "AH BIN",
            "prereq": "Verify current fishing/accessory tier",
            "acquisition": "Compare clean ended BIN sales before crafting from Enchanted Raw Fish/Ink.",
        },
        {
            "id": "A11_DAY_CRYSTAL",
            "name": "Day Crystal (Quartz VIII)",
            "rarity": "Rare",
            "mp": 8,
            "effort": "Medium",
            "cost": day_crystal_cost,
            "source": "Historical BZ",
            "prereq": "Nether Quartz VIII",
            "acquisition": "Craft 4 Enchanted Quartz + 1 Enchanted Quartz Block; verify not already owned.",
        },
        {
            "id": "A12_CAT_TALISMAN",
            "name": "Cat Talisman",
            "rarity": "Uncommon",
            "mp": 5,
            "effort": "Medium",
            "cost": 0.0,
            "source": "Quest",
            "prereq": "Dungeon Hub race (no dungeon run needed)",
            "acquisition": "Talk to Guildford in Dungeon Hub; finish all 4 stages of one race.",
        },
        {
            "id": "A13_FROZEN_CHICKEN",
            "name": "Frozen Chicken",
            "rarity": "Rare",
            "mp": 8,
            "effort": "Medium",
            "cost": 0.0,
            "source": "Seasonal Quest",
            "prereq": "Jerry's Workshop open",
            "acquisition": "Complete Gulliver's 3rd Chicken Race checkpoint when Jerry's Workshop is open.",
        },
        {
            "id": "A14_BAG_SLOTS",
            "name": "Redstone Collection / Accessory Bag (0.27.3)",
            "rarity": "Capacity",
            "mp": 0,
            "effort": "Medium",
            "cost": None,
            "source": "STALE Oct 17",
            "prereq": "0.27.3 revamped default slots (Oct: 59/70)",
            "acquisition": "Verify current bag capacity & Redstone collection before buying new accessories.",
        },
        {
            "id": "A15_CATACOMBS_GOBBLER",
            "name": "Catacombs Gobbler (0.27.3)",
            "rarity": "Epic",
            "mp": 12,
            "effort": "Low",
            "cost": gobbler_craft_cost,
            "source": "Historical BZ (0.27.3)",
            "prereq": "No reqs in 0.27.3 patch notes (verify in-game)",
            "acquisition": "Craft 14 Wither Catalysts + 1 Devourer (vs AH BIN"
            + (f" ~{gobbler_med:,.0f}, n={gobbler_n}" if gobbler_med is not None else "")
            + "). Auto-salvages dungeon drops +10% essence.",
        },
    ]

    for p in paths:
        c = p["cost"]
        mp = p["mp"]
        p["cost_per_mp"] = (c / mp) if (c is not None and mp > 0) else None
    return paths
