# Project Apple

I made Project Apple because I kept buying stuff on the Bazaar that I already had sitting in a sack somewhere. It runs locally on my computer. This repo is just the documentation. I keep the actual project private.

## What I use it for

Say I'm working on Museum donations. I want to know which pieces I already have, what I can craft and whether it's even worth crafting the rest. If two recipes use the same materials, I need to count those materials once across the whole shopping list. Otherwise I'm going back to the Bazaar halfway through.

I also compare the cost of the ingredients to what someone is actually asking for the finished item on the AH. If I need a whole set, one cheap piece doesn't tell me what the set costs.

## What refreshes automatically

The market tools can refresh public Bazaar and Auction House listings. Those endpoints don't require an API key. The dashboard can also reread saved files on my computer. Neither of those actions requests my profile.

## What I need a personal key for

I'd like to click refresh when I need a current list of what I own. That would request my own SkyBlock profile and Museum donations, then use my available inventory, sacks, storage and collections to update the plan locally. The API can't tell me what's in my private island chests.

I removed the automatic profile checks from the Forge tool and disabled profile sync in the dashboard while I wait for approval. The project has local tools for working with older saved files. I'm requesting access for manual lookups only. I won't use the API to track play sessions or poll players in the background.

## What stays private

My source code, saved player data and credentials stay out of this repo. I don't host a service for other players or sell access. I do all the crafting, buying and selling myself in game.

Project Apple is independent and isn't affiliated with or endorsed by Hypixel.

[Application text](Application.txt) · [Hypixel API policy](https://developer.hypixel.net/policies/)
