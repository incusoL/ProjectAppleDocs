"""Find gear and check unlocks against the latest local Apple snapshot."""
import argparse
import re

from ah_deal_scanner import get_json
from museum_live import snapshot


def search_key(value):
    return ' '.join(value.lower().replace('_', ' ').split())


def find(profile, query):
    query = search_key(query)
    for item in profile['items']:
        if query in search_key(item['id']) or query in search_key(item.get('name', '')):
            location = item['location']
            caveat = ''
            if location.startswith('museum/'):
                caveat = ' [donation record]'
            if location.startswith('loadout/'):
                caveat = ' [saved gear]'
            print(f"{item['count']} × {item['id']} · {location}{caveat}")
    for key, qty in profile['sacks'].items():
        if qty and query in search_key(key):
            print(f'{qty:,} × {key} · sacks')


def unlock(profile, query):
    data = get_json('https://api.hypixel.net/v2/resources/skyblock/collections')
    query = search_key(query)
    matches = []
    for category in data['collections'].values():
        for key, collection in category['items'].items():
            for tier in collection['tiers']:
                for reward in tier['unlocks']:
                    if query in search_key(reward) or query in (
                            search_key(collection['name']), search_key(key)):
                        matches.append((key, collection['name'], tier['tier'],
                                        tier['amountRequired'], reward))
    for key, name, tier, needed, reward in matches:
        current = profile['collections'].get(key)
        status = 'unknown' if current is None else f'{max(0, needed-current):,} remaining'
        print(f'{reward} · {name} {tier} · requires {needed:,} · {status}')
    if not matches:
        print('No match in the official collection rewards.')


def npc(query):
    slug = search_key(query).replace(' ', '_').upper()
    if not re.fullmatch(r'[A-Z0-9_]+', slug):
        raise ValueError('Use the NPC name without punctuation')
    entry = get_json('https://raw.githubusercontent.com/NotEnoughUpdates/'
                     'NotEnoughUpdates-REPO/master/items/'+slug+'_NPC.json')
    islands = {'combat_1':'Spider’s Den', 'hub':'Hub', 'foraging_1':'The Park',
               'foraging_2':'Galatea', 'fishing_1':'Backwater Bayou',
               'farming_1':'The Barn', 'dungeon_hub':'Dungeon Hub', 'garden':'Garden'}
    island = entry.get('island', 'Unknown island')
    coords = ', '.join(str(entry.get(axis, '?')) for axis in 'xyz')
    print(f'{query.title()} · {islands.get(island, island)} · {coords}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('find', 'unlock', 'npc'))
    parser.add_argument('query', nargs='+')
    args = parser.parse_args()
    if args.action == "npc":
        return npc(" ".join(args.query))
    profile, _ = snapshot()
    print(f"Profile snapshot {profile['captured_utc']}")
    {'find': find, 'unlock': unlock}[args.action](profile, ' '.join(args.query))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError) as exc:
        raise SystemExit(str(exc)) from None
