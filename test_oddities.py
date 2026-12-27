from oddities import trees,quote,Counter
import unittest

def book(ask,bid):
    return {k:[dict(pricePerUnit=x,amount=n) for n,x in [(1,v),(20,v*ratio)]] for k,v,ratio in [('buy_summary',ask,1.1),('sell_summary',bid,.9)]}
class Oddities(unittest.TestCase):
    def test_recursive(self):
        c={'C':[(1,Counter(A=2,B=1),'C')],'B':[(1,Counter(A=3),'B')]}
        r=list(trees('C',c,{'A':{},'B':{}}))
        self.assertEqual(r[1][1],{'A':5})
        self.assertEqual(len(r),2)
    def test_cycle(self):
        c={'A':[(1,Counter(B=1),'')],'B':[(1,Counter(A=1),'')]}
        self.assertFalse(list(trees('A',c,{'A':{}})))
    def test_stock(self):
        p={'A':book(10,8),'B':book(60,40)}
        q=quote(p,{'A':2},'B',1,1,Counter(A=1))
        self.assertEqual(q['spend'],10)
        self.assertEqual(q['net'],18.5)
        self.assertAlmostEqual(q['adjusted'],21.6)
        self.assertLess(q['stress'],q['net'])
        self.assertIsNone(quote(p,{'A':22},'B',1,1,Counter()))
    def test_npc(self):
        self.assertEqual(quote({'A':book(10,5)},{'A':1},'A',1,1,Counter(),12)['net'],2)
