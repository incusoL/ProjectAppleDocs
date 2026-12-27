import unittest, sqlite3
from unittest.mock import patch
from apple import ROOT, Desk
from inventory import inventory
from analysis import forge_screen, npc_arbitrage_screen
from demand import (ensure_demand_tables, watch_add, watch_set_status,
                    _compute_metrics_map, _evaluate_watchlist, demand_report)

from pathlib import Path
@unittest.skipUnless(Path(__file__).with_name("economy.db").exists(),"Local integration fixture: economy.db")
class Review(unittest.TestCase):
    def setUp(self):
        self.db=db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        src=sqlite3.connect((ROOT/'economy.db').as_uri()+'?mode=ro',uri=True)
        src.backup(db)
        src.close()
        db.execute("delete from demand_watch")
        ensure_demand_tables(db)
        self.t=1798073886407
        self.d=Desk(db,self.t,set(),1.25)
    def test_pause_cap_history(self):
        db=self.db
        key='MITHRIL_PLATE'
        watch_add(db,key,'original',trigger_rule='ds>=0',max_capital=1)
        def signal():
            metrics=_compute_metrics_map(db,self.d,self.t,None)
            return next(r['signal'] for r in _evaluate_watchlist(db,metrics) if r['item']==key)
        self.assertEqual(signal(),'HOLD')
        watch_set_status(db,key,'paused','keep this')
        self.assertEqual(signal(),'PAUSED')
        watch_add(db,key,'changed',trigger_rule='ds>=0',max_capital=1e10)
        self.assertEqual(db.execute("select count(*) from watch_history where outcome_note='keep this'").fetchone()[0],1)
        with self.assertRaises(ValueError): watch_add(db,key,'invalid',trigger_rule='ds>=1;bid_net>oops')
    def test_weighted_delta_and_age(self):
        db=self.db
        db.execute('delete from demand_watch')
        ensure_demand_tables(db)
        db.execute("delete from bz_flow where ts<>?",(self.t,))
        def signal():
            return next(r['signal'] for r in demand_report(db,self.d)['watchlist'] if r['item']=='MITHRIL_PLATE')
        with patch('demand.time.time',return_value=self.t/1000+1):
            self.assertEqual(signal(),'HOLD')
            prev=self.t-123456
            db.execute('insert into bz_flow select ?,id,bid_price*2,ask_price*3,bid_vol,ask_vol,inst_sold_week,inst_bought_week,bid_orders,ask_orders from bz_flow',(prev,))
            db.execute('insert into quote select ?,id,bid,ask,depth from quote where ts=?',(prev,self.t))
            self.assertEqual(_compute_metrics_map(db,self.d,self.t,prev)['MITHRIL_PLATE']['bid_drop_pct'],0)
            self.assertEqual(signal(),'TRIGGERED')
        with patch('demand.time.time',return_value=self.t/1000+901):
            self.assertEqual(signal(),'STALE')
    def test_money_only(self):
        header='slot purpose minion_type tier hopper_coins_before_collect days_since_last_collect'.split()
        rows=[header,['EXAMPLE_X'],['1'],['2','money','Slime','11','1.5M','3'],['3','collection','Cow','3','800','4'],['4','money','Slime','11','15','']]
        data=inventory(rows)
        self.assertEqual([r['daily'] for r in data['rows']],[500000,None,None])
        with self.assertRaises(ValueError):inventory(rows+[rows[3]])
    def test_forge_and_allowance(self):
        for r in forge_screen(self.d,slots=5,login_hours=24):
            self.assertEqual(r['effective_hours']%24,0)
            self.assertAlmostEqual(r['spend'],self.d.price(r['buy'],1))
        for r in npc_arbitrage_screen(self.d,allowance=200000000):
            self.assertLessEqual(r['spend']+r['net'],200000000.01)
