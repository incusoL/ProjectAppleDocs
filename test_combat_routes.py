import unittest
from collections import Counter
from combat_routes import forge, MIX, price
from unittest.mock import patch

class Routes(unittest.TestCase):
    def test_batch(self):
        p={k:{'buy_summary':[dict(amount=4,pricePerUnit=1),dict(amount=4000,pricePerUnit=2)],
              'sell_summary':[dict(amount=500,pricePerUnit=1)]} for k in MIX}
        p['GEMSTONE_MIXTURE']={'sell_summary':[dict(amount=6,pricePerUnit=1000)]}
        n,b,s,full,actual=forge(p,Counter(FINE_JADE_GEM=15),6)
        self.assertEqual(n['FINE_JADE_GEM'],9)
        self.assertEqual(b['FINE_JADE_GEM'],14)
        self.assertAlmostEqual(s,5925)
        self.assertAlmostEqual(actual,s-sum(b.values())-15*.9875)
        self.assertAlmostEqual(full,s-sum(b.values())-30)

    def test_missing_depth(self):
        with self.assertRaises(ValueError): price({},'A',1)

    def test_no_essence(self):
        from combat_routes import armor,SLOTS
        rows=[]
        for slot in SLOTS:
            k='CRIMSON_'+slot
            for stars in (0,5):
                rows.append([k,100+stars,'id'+str(stars),'x',0,{'upgrade_level':stars}])
        with patch('combat_routes.uuid_to_name',return_value='seller'),patch('builtins.print') as out:
            p={k:{'buy_summary':[dict(amount=1000,pricePerUnit=1)]} for k in ['PRECURSOR_GEAR','HOT_POTATO_BOOK','ENCHANTED_BAKED_POTATO','SUGAR_CANE']}
            armor(p,{x[0]:{'upgrade_costs':[]} for x in rows},0,rows)
            out.assert_any_call('5+ base subtotal',420)
