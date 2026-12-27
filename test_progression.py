import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import api_guard
import bank_sync
import bin_watch
import bz_shopping_calc as bz
import collect
import market_radar
import progression
import recipe_db
import refresh
from apple import market_id


class ProgressionTests(TestCase):
    def test_mix_npc_and_depth(self):
        s=progression.exit_split([[110,2,1],[101,4,1]],5,100,.9875)
        self.assertEqual((s['bazaar'],s['npc'],s['proceeds']),(2,3,517.25))

    def test_no_invented_exit(self):
        s=progression.exit_split([[2,2,1]],5,None,1)
        self.assertEqual(s['unpriced'],3)
        self.assertEqual(s['proceeds'],4)

    def test_no_museum_or_wardrobe_duplication(self):
        d={'sacks':{'G':2},'items':[dict(id='G',location=loc,count=1)
          for loc in ('museum/items/1','inventory/backpack_icons/2','inventory/backpack_contents/2',
                      'inventory/inv_contents','loadout/armor/2','inventory/inv_armor')]}
        self.assertEqual(progression.counts(d)['G'],4)

    def test_owner_confirmation_survives_empty_api(self):
        key='PERSONAL_COMPACTOR_COMBAT_4000'
        d=dict(collections={'SPIDER_EYE':6360},items=[])
        entries=[{'ownership':{key:True}},{}]
        self.assertFalse(any(a['id']==key for a in progression.accessories(d,None,entries)))
        entries.append({'ownership':{key:False}})
        self.assertNotIn(key,progression.confirmed_owned(entries))

    def test_manual_higher_tier(self):
        rows=progression.accessories(dict(collections={},items=[]),None,
            [{'ownership':{'SCARF_GRIMOIRE':True}}])
        self.assertFalse(any(a['id']=='SCARF_STUDIES' for a in rows))

    def test_missing_higher_tier(self):
        d=dict(collections={},items=[dict(id='SCARF_THESIS',location='inventory/inv_contents',count=1)])
        r=progression.accessories(d,None,entries=[])
        self.assertFalse(any(a['id']=='SCARF_STUDIES' for a in r))
        self.assertTrue(all(a['cost'] is None for a in r))

    def test_profile_schema(self):
        ident=bank_sync.inv.UUID
        m=dict(loadout={'armor':{}},skill_tree={'nodes':{'mining':{'efficient_miner':32}}},
            leveling={'completed_tasks':['OTHER','BANK_UPGRADE_DELUXE']},
            dungeons={'dungeon_types':{'catacombs':{'experience':3450,'best_runs':['private']}}})
        with patch('profile_sync.snapshot',return_value={'coverage':{'inventory/inv_contents':{'status':'decoded'}}}):
            data=bank_sync.extract(dict(profile_id=bank_sync.inv.PROFILE,members={ident:m}),{})
        self.assertEqual(data['bank_tasks'],['BANK_UPGRADE_DELUXE'])
        self.assertEqual(data['mining_tree']['efficient_miner'],32)
        self.assertNotIn('private',json.dumps(data))


class MarketTests(TestCase):
    def test_variant_and_duplicate(self):
        self.assertEqual(bz.requests_by_id(['RAW_FISH:2:8','raw_fish:2:56']),{'RAW_FISH:2':64})
        self.assertEqual(market_id('RAW_FISH-2',{'RAW_FISH:2':[]}), 'RAW_FISH:2')
        self.assertEqual(market_id('X-2',{}),'X-2')
        with self.assertRaises(ValueError):
            bz.requests_by_id(['ABC:0'])

    def test_unpriced_basket(self):
        self.assertIsNone(bz.total([{'cost':4},{'cost':None}],'cost'))
        for raw in ['ENCHANTED_LEATHER','ENCHANTED_STRING']:
            self.assertEqual(bz.RAW_PAIRS[raw][1],160)
        book={'X':dict(sell_summary=[dict(pricePerUnit=10,amount=1)],
                       buy_summary=[dict(pricePerUnit=10.1,amount=1)])}
        q=bz.quote_item(book,'X',2)
        self.assertIsNone(q['order_cost'])
        self.assertIsNone(q['inst_cost'])
        self.assertEqual(bz.verdict(q),'SHORT_BOOK')

    def test_stable_wall(self):
        def book(ts,prices):
            return SimpleNamespace(ts=ts,books={'X':[[[p,2000,1] for p in prices],[[600000,100,1]]]},
                                   blocked=set(),hot=set())
        books=[book(500000,[500001,500000]),book(300000,[500001,500000]),book(1,[500000,200000])]
        self.assertFalse(market_radar.shifts(books))
        books[-1]=book(1,[200001,200000])
        self.assertEqual(market_radar.shifts(books)[0]['item'],'X')

    def test_expired_or_sold_bins(self):
        a=dict(uuid='abc',item_name='Example',item_bytes='x',starting_bid=20,start=2,end=8,bin=True)
        with patch('bin_watch.decode_items',return_value=[{'Count':1,'tag':{'ExtraAttributes':{'id':'X'}}}]):
            self.assertEqual(bin_watch.candidate(a,3,{'example':'X'})[1]['price'],20)
            self.assertIsNone(bin_watch.candidate(a,8,{'example':'X'}))
            self.assertIsNone(bin_watch.candidate(dict(a,bids=[1]),3,{'example':'X'}))
            self.assertIsNone(bin_watch.candidate(dict(a,bin=False),3,{'example':'X'}))

    def test_duplicate_lots(self):
        page=dict(success=True,auctions=[dict(uuid='dup',bin=False)]*2,page=0,lastUpdated=2000,
                  totalAuctions=2,totalPages=1)
        with self.assertRaises(ValueError):
            bin_watch.scan(lambda url:page,lambda:3)


class SafetyTests(TestCase):
    def test_local_backoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger=Path(tmp)/'ledger'
            api_guard.reserve(ledger,10,900)
            with self.assertRaises(RuntimeError):
                api_guard.reserve(ledger,909)
            api_guard.reserve(ledger,911)

    def test_ledger_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger=Path(tmp)/'ledger'
            api_guard.reserve(ledger,10)
            with sqlite3.connect(ledger) as db:
                db.executemany('insert into recent values(?)',[(10,)]*239)
            with self.assertRaises(RuntimeError):
                api_guard.reserve(ledger,309)
            api_guard.reserve(ledger,311)

    def test_publish_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,b=Path(tmp)/'source',Path(tmp)/'target'
            a.write_text('mine')
            b.write_text('newer')
            with self.assertRaises(RuntimeError):
                refresh.publish(a,b,None)
            self.assertEqual(b.read_text(),'newer')

    def test_staging_refuses_sidecar(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=Path(tmp)/'state.db'
            Path(str(a)+'-wal').touch()
            with self.assertRaises(RuntimeError):
                refresh.closed(a)

    def test_preserve_late_quote(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        collect.setup(db)
        db.execute('create table quote(ts integer,id text,bid real,ask real,depth text)')
        base=1800000000000
        for t in [base,base+9*86400000]:
            db.execute("insert into quote values(?,'X',1,2,'[]')",(t,))
        collect.compact(db)
        db.execute("insert into quote values(?,'X',3,4,'[]')",(base+1,))
        collect.compact(db)
        self.assertEqual(db.execute('select count(*) from quote').fetchone()[0],2)
        self.assertEqual(db.execute('select sum(samples) from price_hour').fetchone()[0],1)

    def test_cycle(self):
        db=recipe_db.connect(':memory:')
        self.addCleanup(db.close)
        for a,b in [('X','Y'),('Y','X')]:
            recipe_db.upsert_recipe(db,dict(item_id=a,display_name=a,source='test',ingredients=[dict(id=b,qty=1)]))
        with self.assertRaises(ValueError):
            recipe_db.expand_chain(db,'X')


class DungeonTests(TestCase):
    def test_mixed_gates(self):
        items=[dict(id='ZOMBIE_SOLDIER_'+part,location='loadout/armor/9/'+part,lore=lore)
               for part,lore in [('BOOTS',['§cRequires Catacombs Skill 14 while in The Catacombs.']),
                                 ('CHESTPLATE',[]),('LEGGINGS',[])]]
        self.assertEqual([r['item'] for r in progression.armor_gates(items,9,2)],['Zombie Soldier Boots'])
        self.assertEqual(progression.armor_gates(items,14,2),[])
        self.assertEqual(len(progression.armor_gates(items,8,2)),3)

    def test_f5_hard_gate(self):
        gear=[dict(id='STARRED_SHADOW_ASSASSIN_BOOTS',location='loadout/armor/5/BOOTS')]
        self.assertTrue(progression.armor_gates(gear,20,4))
        self.assertFalse(progression.armor_gates(gear,14,5))
