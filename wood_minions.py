"""Read-only offline yield comparison for the six classic wood minions."""
import argparse
from datetime import datetime, timezone

from ah_deal_scanner import get_json
from fleet_plan import harvest, sell, slime

WOODS = {
    "Oak": "LOG", "Spruce": "LOG:1", "Birch": "LOG:2",
    "Jungle": "LOG:3", "Acacia": "LOG_2", "Dark Oak": "LOG_2:1",
}
SECONDS = {9: 33, 11: 27, 12: 23}


def compare(bazaar, npc, tier, slots, days):
    logs = 3 * harvest(SECONDS[tier], .25) * slots * days
    rows = []
    for name, raw in WOODS.items():
        compact = "ENCHANTED_" + name.upper().replace(" ", "_") + "_LOG"
        units, remainder = divmod(int(logs), 160)
        direct = sell(bazaar, raw, int(logs))
        dense = sell(bazaar, compact, units)
        tail = sell(bazaar, raw, remainder)
        rows.append((name, direct, dense + tail if dense is not None and tail is not None else None,
                     .7 * logs / days * npc[raw]))
    return logs, rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tier", type=int, choices=SECONDS, default=11)
    parser.add_argument("--slots", type=int, default=1)
    parser.add_argument("--days", type=int, default=1)
    args = parser.parse_args()
    if min(args.slots, args.days) < 1:
        parser.error("Slots and days must be positive")
    market = get_json("https://api.hypixel.net/v2/skyblock/bazaar")
    items = get_json("https://api.hypixel.net/v2/resources/skyblock/items")["items"]
    npc = {item["id"]: item["npc_sell_price"] for item in items if "npc_sell_price" in item}
    logs, rows = compare(market["products"], npc, args.tier, args.slots, args.days)
    print(datetime.fromtimestamp(market["lastUpdated"] / 1000, timezone.utc))
    print(f"{logs:,.0f} raw logs per batch. Raw sale / compacted sale / hopper per day.")
    for name, raw, compact, hopper in sorted(rows, key=lambda r: r[2] or 0, reverse=True):
        print(name, *[f"{v:,.0f}" if v is not None else "Unavailable" for v in (raw, compact, hopper)])
    print(f"Slime XI hopper reference per slot/day: {slime(11, .25):,.0f}")


if __name__ == "__main__":
    main()
