import base64
import gzip
import unittest
from unittest.mock import patch
import bank_sync as b
import ah_deal_scanner as ah


class AppleIntegration(unittest.TestCase):
    def test_reject_museum_only(self):
        p = dict(profile_id=b.inv.PROFILE, cute_name="Apple", members={b.inv.UUID:{"inventory":{}}})
        blob = base64.b64encode(gzip.compress(bytes.fromhex("0a0000090001690a0000000000"))).decode()
        museum = {"members":{b.inv.UUID:{"items":{"item":{"data":blob}}}}}
        with self.assertRaises(RuntimeError):
            b.extract(p,museum)
        p["members"][b.inv.UUID]["inventory"]["inv_contents"] = {"data":blob}
        snapshot = b.extract(p,museum)
        self.assertIsNone(snapshot["collection_gold"])
        self.assertEqual(snapshot["coverage"]["inventory/inv_contents"]["status"],"decoded")
        with self.assertRaises(RuntimeError):
            b.extract(dict(p,profile_id="other"),museum)

    def test_silex_depth(self):
        item = dict(rc=0, mod="none", ench={"efficiency":7}, gems={})
        book = {"SIL_EX":{"buy_summary":[dict(pricePerUnit=10,amount=1),dict(pricePerUnit=20,amount=1)]}}
        self.assertEqual(ah.compute_rebuild_cost(item,100,book)[0],130)
        with self.assertRaises(ah.Unpriced):
            ah.compute_rebuild_cost(item,100,{})
        with self.assertRaises(ah.Unpriced):
            ah.bz_ask(book,"SIL_EX",3)

    def test_upgraded_base(self):
        item = dict(rc=0, mod="none", ench={}, gems={}, unlocked_slots=[],price=200)
        self.assertEqual(ah.clean_price([item,dict(item,price=100,rc=1)]),200)
        self.assertIsNone(ah.clean_price([dict(item,mod="fleet")]))

    def test_mixed_market(self):
        with patch.object(ah,"get_json",side_effect=[dict(products={},lastUpdated=1),
                dict(page=0,totalPages=2,lastUpdated=1),dict(page=1,lastUpdated=2)]):
            with self.assertRaises(RuntimeError):
                ah.scan_item("TEST")


class KeyLookup(unittest.TestCase):
    @patch.dict("os.environ", {"HYPIXEL_API_KEY":"fixture"}, clear=True)
    def test_disabled_by_default(self):
        with self.assertRaises(RuntimeError):
            b.hypixel_key()

    @patch.dict("os.environ", {"APPLE_APPROVED":"1","HYPIXEL_API_KEY":"fixture"}, clear=True)
    def test_manual_auth(self):
        self.assertEqual(b.hypixel_key(),"fixture")
