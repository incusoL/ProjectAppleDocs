import unittest
from collections import defaultdict
from fleet_plan import plan,cash,price,slime

from pathlib import Path
@unittest.skipUnless(Path(__file__).with_name("fleet_snapshot.json").exists(),"Local integration fixture: fleet_snapshot.json")
class FleetPlanTests(unittest.TestCase):
    def setUp(self):
        self.inv=dict(crafted_generators=list(range(303)),minion_slot_tiers=[1,2,3,4,5],
                      items=[],sacks=dict(LOG=100,ENCHANTED_GOLD=68,ENCHANTED_GOLD_BLOCK=84,
                      SLIME_BALL=191,ENCHANTED_COAL_BLOCK=4,ENCHANTED_IRON=5,FISHING_ROD=1))
        self.bz={'lastUpdated':1000,'products':defaultdict(lambda:{'buy_summary':[{'amount':50000,'pricePerUnit':2}],'sell_summary':[{'amount':50000,'pricePerUnit':1}]})}
    def test_reuse(self):
        r=plan(self.inv,self.bz)
        self.assertEqual([r['orders'][k][0] for k in ['SLIME_BALL','ENCHANTED_SLIME_BALL','ENCHANTED_SLIME_BLOCK','ENCHANTED_GOLD_BLOCK','DIAMOND_SPREADING','ENCHANTED_COAL_BLOCK','ENCHANTED_IRON']],[9457,8928,72,31,4,8,13])
        self.assertEqual(r['rods'],100)
        self.assertEqual(r['fish_sales'][2]['enchanted'],33.75)
        self.assertAlmostEqual(r['total'],r['hosts']+r['hardware']+r['fish'])
        self.assertEqual(plan(self.inv,self.bz,2)['rods'],50)
    def test_upgrades(self):
        self.assertAlmostEqual(slime(11,.25)/slime(9,.25),4/3)
        self.assertEqual(plan(self.inv,self.bz,3,8)['orders']['ENCHANTED_SLIME_BLOCK'][0],136)
        self.assertNotIn('ENCHANTED_SLIME_BLOCK',plan(self.inv,self.bz,3,0,9)['orders'])
    def test_no_phantom_fills(self):
        with self.assertRaises(ValueError):cash(price(self.bz['products'],{'SLIME_BALL':50001}))
        self.bz['products']['ENCHANTED_CLOWNFISH']['sell_summary']=[]
        self.assertIsNone(plan(self.inv,self.bz)['fish_sales'][2]['daily'])
