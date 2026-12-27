import math
import sqlite3
import unittest
from apple import ROOT, Desk
from research_models import minion_screen


from pathlib import Path
@unittest.skipUnless(Path(__file__).with_name("economy.db").exists(),"Local integration fixture: economy.db")
class FleetTests(unittest.TestCase):
    def setUp(self):
        with sqlite3.connect((ROOT / 'economy.db').as_uri() + '?mode=ro', uri=True) as db:
            self.d = Desk(db, 1798068706439, set(), 1.25)
        db.close()

    def row(self, key='Sand XI (SC3000 + Lesser', **kw):
        return next(r for r in minion_screen(self.d, **kw) if key in r['setup'])

    def test_timers_and_half_before_compacting(self):
        o = self.row()['outputs']
        self.assertEqual((o['SOULFLOW'], o['RAW_SOULFLOW']), (2, 147))
        self.assertEqual((o['ENCHANTED_SAND'], o['SAND']), divmod(4153//2, 160))
        self.assertEqual(self.row(loaded=True)['outputs']['SOULFLOW'], 3)
        v = self.row('Voidling')['outputs']
        self.assertEqual(160*v['SOULFLOW'] + v['RAW_SOULFLOW'], (86400//105)*133//100)
        self.assertEqual(160*v['ENCHANTED_OBSIDIAN'] + v['OBSIDIAN'], 2250*5//4)

    def test_thin_depth_and_hardware(self):
        for k in ['SUPER_COMPACTOR_3000','ENCHANTED_LAVA_BUCKET','LESSER_SOULFLOW_ENGINE']:
            self.d.books[k] = [[], [[10,1,1],[20,1,1]]]
        self.d.books['SOULFLOW'] = [[[50000,2,1],[30000,2,1]],[]]
        self.d.npc.pop('SOULFLOW',None)
        params = dict(include_hardware=True, base_daily=0, upgrade_cost=100, unlock_cost=70)
        row = self.row(count=2, **params)
        self.assertAlmostEqual(row['fleet_daily'],2*self.row(**params)['fleet_daily']-40000*self.d.tax)
        self.assertEqual(row['fleet_hardware_cost'], 90)
        self.assertAlmostEqual(row['payback_days'],360/row['fleet_daily'])
        row = self.row(count=3, **params)
        self.assertTrue(math.isinf(row['fleet_hardware_cost']))
        self.assertTrue(math.isinf(row['payback_days']))
        self.assertIn('SOULFLOW',row['unpriced'])

    def test_hopper_kit(self):
        r=self.row('Slime XI')
        self.assertEqual(r['slot_daily'],66150)
        self.assertNotIn('SUPER_COMPACTOR_3000',r['hardware'])
        self.assertIn('ENCHANTED_HOPPER',r['hardware'])

class InventoryTests(unittest.TestCase):
    def test_untimed_cash_keeps_hardware(self):
        from inventory import inventory
        result=inventory([['slot','purpose','minion_type','tier','hopper_coins_before_collect','days_since_last_collect','fuel'],
                          ['EXAMPLE','money','Snow',11,5,1,'Lava'],
                          [1,'money','Slime',9,123,None,'Plasma'],
                          [2,'collection','Obsidian',11,456,2,'Lava'],
                          [3]])
        self.assertEqual(len(result['rows']),2)
        self.assertEqual(result['rows'][0]['hopper_coins'],123)
        self.assertEqual(result['rows'][0]['setup']['fuel'],'Plasma')
        self.assertIsNone(result['rows'][0]['daily'])
        self.assertIsNone(result['rows'][1]['daily'])
