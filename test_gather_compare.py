import unittest
from gather_compare import walk, exits, threshold, trial

class Gathering(unittest.TestCase):
    def setUp(self):
        def side(price, n):
            return dict(pricePerUnit=price, amount=n)
        self.p={"LOG":{"sell_summary":[side(1,200),side(3,2)]},
                "ENCHANTED_OAK_LOG":{"sell_summary":[side(500,1)]},
                "FISH_BAIT":{"buy_summary":[side(6,10),side(2,1)]}}

    def test_depth(self):
        self.assertEqual(walk(self.p,"LOG",4,tax=.25),6)
        self.assertIsNone(walk(self.p,"LOG",203))
        self.assertEqual(threshold(self.p,"LOG",6,0),3)

    def test_tail(self):
        self.assertEqual(exits(self.p,"Oak",161,0),(165,503))
        self.assertEqual(exits(self.p,"Oak",2,0),(6,6))

    def test_cost(self):
        r=dict(seconds=120,drops={"LOG":4},used={"FISH_BAIT":2})
        self.assertEqual(trial(self.p,r,0),0)
        r["used"]["FISH_BAIT"]=12
        self.assertIsNone(trial(self.p,r,0))
