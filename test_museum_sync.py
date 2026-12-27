import unittest
from museum_sync import sync, parse_museum, select_profile

UUID="11111111111111111111111111111111"
PROFILE={"cute_name":"Apple","profile_id":"fixture-id","members":{UUID:{"collection":{"GOLD_INGOT":250000}}}}
class MuseumTests(unittest.TestCase):
    def test_profile_selection_and_donation_map(self):
        calls=[]
        def get(url,key=None):
            calls.append((url,key))
            if len(calls)==1: return {"id":UUID,"name":"Fixture"}
            if len(calls)==2: return {"profiles":[{"cute_name":"Orange","members":{}},PROFILE]}
            return {"members":{UUID:{"items":{"LAPIS_ARMOR":{"borrowing":True,"items":{"data":"omit"}}},"special":[]}}}
        result=sync("Fixture","Apple","dummy-key",get)
        self.assertEqual(result["donation_keys"],["LAPIS_ARMOR"])
        self.assertEqual(result["gold_collection"],250000)
        self.assertEqual(result["donations"]["LAPIS_ARMOR"],{"borrowing":True})
        self.assertIsNone(calls[0][1])
        self.assertTrue(calls[2][0].endswith("museum?profile=fixture-id"))
    def test_private_missing_member(self):
        with self.assertRaises(RuntimeError):
            parse_museum({"members":{}},PROFILE,UUID,"Fixture")
    def test_profile_empty_donations_valid(self):
        result=parse_museum({"members":{UUID:{"items":{}}}},PROFILE,UUID,"Fixture")
        self.assertEqual(result["donation_key_count"],0)
    def test_wrong_profile_rejected(self):
        with self.assertRaises(RuntimeError):
            select_profile({"profiles":[PROFILE]},"Orange",UUID)
