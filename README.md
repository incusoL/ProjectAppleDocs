# Project Apple

Private, strictly read only Python application for personal Hypixel SkyBlock progression and economic analysis. The application runs locally. This repository contains the source for the review version and [the application description](Application.txt).

## Profile access

I request my own profile information manually to account for materials I already own and items I have already donated to the Museum. For example, if multiple recipes require the same material, the calculator totals those requirements before deducting available stock.

[bank_sync.py](bank_sync.py) requests my SkyBlock profiles once, selects Apple, then requests Museum data for that profile. [profile_sync.py](profile_sync.py) decodes inventory data and [museum_sync.py](museum_sync.py) reads donation records. Each successful import replaces a single local file, `~/.projectapple-public/current/current.json`. The optional profile flag in [bz_shopping_calc.py](bz_shopping_calc.py) requests current inventory for that calculation only.

Authenticated commands are disabled by default. They require approval and locally configured credentials. The published version omits the earlier Forge polling and profile comparison tools. It has no scheduled profile requests, session tracking or gameplay automation.

## Public market data

[collect.py](collect.py) stores market observations locally. [ah_deal_scanner.py](ah_deal_scanner.py) compares auction listings and equipment upgrades. [gather_compare.py](gather_compare.py) compares gathering outputs. [museum_engine](museum_engine) contains the donation planner, recipe calculations and Museum interface. The interface can refresh public market prices and reread the saved local profile. It cannot initiate a profile request.

## Running the public tools

With Python 3.12, run the following from the repository root. The tests run offline. The two examples request public market data without a key.

```sh
python3 -B -m unittest discover
python3 -B bz_shopping_calc.py ENCHANTED_COAL:112
python3 -B gather_compare.py woods --qty 1600
```

This is a source release. Private databases, generated dashboards, credentials, personal configuration and inventory files are excluded. Some integration tests skip when local fixtures are absent. The full Museum planner also needs local item data, a recipe archive and the NumPy and SciPy solver dependencies.

Museum data derived from [NotEnoughUpdates Repository](https://github.com/NotEnoughUpdates/NotEnoughUpdates-REPO) is covered by [LICENSE-NEU](LICENSE-NEU).

Project Apple is independent and is not affiliated with or endorsed by Hypixel.
