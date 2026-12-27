import unittest
from apple import *
from books import mixes,frontier

from pathlib import Path
@unittest.skipUnless(Path(__file__).with_name("economy.db").exists(),"Local integration fixture: economy.db")
class Checks(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        src=sqlite3.connect((ROOT/'economy.db').as_uri()+'?mode=ro',uri=True)
        src.backup(self.db)
        src.close()
        self.db.execute('delete from demand_watch')
        self.d=Desk(self.db,1798068706439,set(),1.25)
    def tearDown(self):self.db.close()
    def test_helix(self):
        self.assertAlmostEqual(self.d.price({'ESSENCE_FOSSIL':25},0)*.9875-self.d.price({'HELIX':1},1),9842.08125,places=1)
    def test_depth(self):
        self.assertEqual(fill([[2,2,1],[4,5,1]],5),16)
        self.assertFalse(isfinite(fill([[1,2,1]],3)))
    def test_recursive(self):
        plans=list(self.d.paths('ENCHANTED_GLISTERING_MELON',1,3))
        self.assertTrue(any(b['GOLD_INGOT']==228 and b['MELON']==256 for b,s in plans))
    def test_mix(self):
        self.assertTrue(all(sum(x*2**i for i,x in enumerate(m))==16 for m in mixes()))
        self.assertTrue(frontier(self.d,'ENCHANTMENT_REJUVENATE'))
    def test_hold(self):
        e=[dict(kind='block',id='HELIX')]
        d=Desk(self.db,1798068706439,status(e),1.25)
        self.assertNotIn(2904,d.makers['ESSENCE_FOSSIL'])
        self.assertFalse(status(e+[dict(kind='resume',id='HELIX')]))
    def test_no_cycles(self):
        self.assertFalse(list(self.d.paths('HELIX',1,4,{'HELIX'})))
    def test_npc_exit_and_flags(self):
        val,ch,ok=self.d.exit_value('ENCHANTED_SNOW_BLOCK',1,allow_npc=True)
        self.assertTrue(ok)
        self.assertEqual(ch,'NPC')
        self.assertEqual(val,600.0)
        self.d.books['TEST_DUST']=[[],[[0.1,10,1]]]
        flags=self.d.risk_flags({'TEST_DUST':1},'HELIX',[(2904,1,0)])
        self.assertIn('DUST_ASK:TEST_DUST@0.1',flags)
        self.assertIn('CHECK_GATE',flags)
    def test_research_models(self):
        from research_models import accessory_paths,composter_screen,gathering_screen,minion_screen
        g=gathering_screen(self.d,qty=5000,mins=5.0)
        self.assertGreaterEqual(len(g),10)
        self.assertTrue(all(r['best_coins']>=0 for r in g))
        m=minion_screen(self.d,count=1,speed_bonus=25.0,hopper_rate=0.70)
        snow=next(x for x in m if x['setup']=='Snow XI (SC3000 + DiamSpread)')
        self.assertLess(snow['slot_daily'],100000.0)
        sand_sf=next(x for x in m if 'Sand XI' in x['setup'] and 'Lesser Engine' in x['setup'])
        snow_sf=next(x for x in m if 'Snow XI' in x['setup'] and 'Lesser Engine' in x['setup'])
        void_sf=next(x for x in m if 'Voidling XI' in x['setup'])
        self.assertGreater(sand_sf['slot_daily'],snow_sf['slot_daily'])
        self.assertIn('NO HOPPER',sand_sf['note'])
        self.assertGreater(void_sf['slot_daily'],sand_sf['slot_daily'])
        comp=composter_screen(self.d)
        self.assertIn('best_om',comp)
        self.assertEqual(comp['base_tank_hrs'],1.67)
        acc=accessory_paths(self.d)
        self.assertEqual(acc[0]['id'],'A00_HASTE_CHECK')
        self.assertTrue(any(a['id']=='A01_DELETOR_4000' and a['mp']==5 for a in acc))
        autostep=next(a for a in acc if a['id']=='A05_AUTOSTEP')
        self.assertEqual(autostep['rarity'],'Common')
        self.assertEqual(autostep['mp'],3)
        self.assertIn('0.28',autostep['source'])
        gobbler=next(a for a in acc if a['id']=='A15_CATACOMBS_GOBBLER')
        self.assertEqual(gobbler['mp'],12)
        self.assertGreaterEqual(len(acc),16)
        self.assertIn('volume_slip_pct',g[0])
    def test_analysis_suite(self):
        from analysis import (
            ah_bin_net,
            ah_comparables,
            bits_shop_screen,
            book_combines_screen,
            build_review_digest,
            bz_to_ah_screen,
            ensure_route_meta,
            estimate_active_time,
            forge_screen,
            forward_validate,
            get_provenance,
            npc_arbitrage_screen,
            saturation_alerts,
        )
        ensure_route_meta(self.db)
        self.assertEqual(get_provenance(self.db,'ESSENCE_FOSSIL')['status'],'metadata_verified')
        self.assertEqual(get_provenance(self.db,'ENCHANTED_INK_PUDDLE')['status'],'rejected')
        forge=forge_screen(self.d)
        self.assertGreater(len(forge),10)
        self.assertIn('coins_per_slot_hr',forge[0])
        npca=npc_arbitrage_screen(self.d)
        self.assertTrue(all(r['net']>0 and r['top_ask']<r['npc_value'] for r in npca))
        ah=ah_comparables(self.db,min_lots=2)
        pet_rows=[r for r in ah if r['item']=='PET' or r['item'].startswith('PET (')]
        self.assertTrue(all(not r['comparable'] for r in pet_rows))
        # Tiered BIN fee brackets
        self.assertAlmostEqual(ah_bin_net(500_000),495_000.0)
        self.assertAlmostEqual(ah_bin_net(2_000_000),1_960_000.0)
        self.assertAlmostEqual(ah_bin_net(40_000_000),38_800_000.0)
        self.assertAlmostEqual(ah_bin_net(40_000_000,derpy=True),37_600_000.0)
        self.assertAlmostEqual(ah_bin_net(200_000_000),193_000_000.0)
        # Book combines must exclude non-combinable T6->T7, Dedication 4, and dust asks
        latest_ts=self.db.execute('SELECT MAX(ts) FROM quote').fetchone()[0]
        latest_desk=Desk(self.db,latest_ts,set(),1.25)
        bks=book_combines_screen(latest_desk,min_net=20_000.0,limit=30)
        book_ids={r['product'] for r in bks}
        self.assertNotIn('ENCHANTMENT_POWER_7',book_ids)
        self.assertNotIn('ENCHANTMENT_PROTECTION_7',book_ids)
        self.assertNotIn('ENCHANTMENT_DEDICATION_4',book_ids)
        self.assertNotIn('ENCHANTMENT_ULTIMATE_COMBO_5',book_ids)
        self.assertNotIn('ENCHANTMENT_ULTIMATE_BANK_5',book_ids)
        # BZ -> AH & Bits Shop screens
        bzah=bz_to_ah_screen(latest_desk,min_profit=25_000.0,min_roi=15.0,limit=20)
        self.assertTrue(any(r['product']=='CATACOMBS_GOBBLER' and not r['nbt_risk'] for r in bzah))
        bits=bits_shop_screen(latest_desk)
        self.assertGreater(bits['breakeven_fame1_4800'],bits['breakeven_paragon_11520'])
        self.assertTrue(any(o['item']=='GOD_POTION_2' for o in bits['options']))
        act,idle=estimate_active_time(self.d,[(2789,1,0)],{'ENCHANTMENT_REJUVENATE_1':16})
        self.assertGreater(act,40.0)
        val=forward_validate(self.db)
        self.assertGreaterEqual(len(val),5)
        self.assertEqual(val[0]['id'],'R01_REJUV_I_TO_V')
        alerts=saturation_alerts(self.db)
        self.assertTrue(isinstance(alerts,list))
        rev=build_review_digest(self.db,self.d,journal())
        self.assertIn('validation',rev)
        self.assertIn('min_ingame_requests',rev)
    def test_demand_and_aitl(self):
        import collect
        from demand import (
            _evaluate_rule,
            build_aitl_packet,
            demand_report,
            ensure_demand_tables,
            watch_add,
            watch_set_status,
        )
        # 1. Verify Hypixel quick_status mapping is never inverted
        mem=sqlite3.connect(':memory:')
        mem.execute('CREATE TABLE quote(ts integer,id text,bid real,ask real,depth text,primary key(ts,id))')
        mem.execute('CREATE TABLE events(ts int primary key,mayor text,minister text,details text)')
        collect.setup(mem)
        payload={
            'success':True,
            'lastUpdated':1000000,
            'products':{f'SYN_{i}':{'sell_summary':[],'buy_summary':[],'quick_status':{}} for i in range(100)} | {
                'TEST_HOT':{
                    'sell_summary':[{'pricePerUnit':100.0,'amount':500,'orders':5}],
                    'buy_summary':[{'pricePerUnit':120.0,'amount':200,'orders':4}],
                    'quick_status':{
                        'sellPrice':99.0,'buyPrice':121.0,
                        'sellVolume':5000,'buyVolume':200,
                        'sellMovingWeek':1000,'buyMovingWeek':7000,
                        'sellOrders':10,'buyOrders':8,
                    },
                }
            },
        }
        collect.ingest(mem,'skyblock/bazaar',payload)
        row=mem.execute('SELECT bid_vol,ask_vol,inst_sold_week,inst_bought_week,bid_orders,ask_orders FROM bz_flow WHERE id=?',('TEST_HOT',)).fetchone()
        self.assertEqual(row,(5000,200,1000,7000,10,8))
        # Test watch CRUD on isolated in-memory DB
        ensure_demand_tables(mem)
        watch_add(mem,'TEST_HOT','test hyp',status='watching',trigger_rule='ds>=2.0',stop_rule='sup>=3.0',max_capital=500000.0)
        self.assertTrue(watch_set_status(mem,'TEST_HOT','paused','paused after check'))
        self.assertEqual(mem.execute('SELECT status FROM demand_watch WHERE item=?',('TEST_HOT',)).fetchone()[0],'paused')
        mem.close()
        # 2. Verify rule evaluator semantics (all for trigger, any for stop)
        ok_t,m_t=_evaluate_rule('ds>=1.5;sup<=0.5',{'ds':2.0,'sup':0.2},'all')
        self.assertTrue(ok_t)
        self.assertEqual(len(m_t),2)
        ok_t2,_=_evaluate_rule('ds>=1.5;sup<=0.5',{'ds':2.0,'sup':1.2},'all')
        self.assertFalse(ok_t2)
        ok_s,_=_evaluate_rule('sup>=3.0;bid_drop>=15',{'sup':0.2,'bid_drop':20.0},'any')
        self.assertTrue(ok_s)
        # 3. Verify live economy.db demand classifications & AITL packet
        latest_ts=self.db.execute('SELECT MAX(ts) FROM quote').fetchone()[0]
        latest_desk=Desk(self.db,latest_ts,set(),1.25)
        rep=demand_report(self.db,latest_desk,limit=20)
        self.assertGreaterEqual(rep['flow_snapshots'],1)
        meetable_ids={r['item'] for r in rep['meetable']}
        self.assertNotIn('MITHRIL_PLATE',meetable_ids)
        self.assertTrue(all(r['route']['offer_net']>0 for r in rep['meetable']))
        mm_ids={r['item'] for r in rep['market_make']}
        self.assertNotIn('SHARD_NEWT',mm_ids)
        self.assertNotIn('CORRUPT_SOIL',mm_ids)
        claw=next((r for r in rep['saturation_traps'] if r['item']=='ANCIENT_CLAW'),None)
        if claw:
            self.assertEqual(claw['outcome'],'NPC_ARB_OK_NOT_HOLD')
        ah_ids={r['item'] for r in rep['ah_hot']}
        self.assertNotIn('PET',ah_ids)
        self.assertNotIn('UNKNOWN',ah_ids)
        pkt=build_aitl_packet(self.db,latest_desk,journal(),limit=8)
        dumped=json.dumps(pkt,allow_nan=False)
        self.assertIn('aitl-v1',dumped)
        self.assertFalse(pkt['freshness']['unattended_collector'])
