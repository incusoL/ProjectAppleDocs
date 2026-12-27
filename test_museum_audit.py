import unittest,re
from pathlib import Path

from pathlib import Path
@unittest.skipUnless(Path(__file__).with_name("MuseumAudit.txt").exists(),"Local integration fixture: MuseumAudit.txt")
class MuseumAudit(unittest.TestCase):
    def test_saved_routes(self):
        report=Path(__file__).with_name('MuseumAudit.txt').read_text()
        plans=report.split('━'*54)[1:]
        self.assertEqual(len(plans),5)
        for plan in plans:
            ids=re.findall(r'/viewauction (\w+)',plan)
            self.assertEqual(len(ids),len(set(ids)))
            self.assertNotIn('Enchanted Diamond Block',plan)
            self.assertNotIn('Enchanted Gold Block',plan)
            self.assertGreaterEqual(int(plan.strip().splitlines()[-1].split()[0]),600)
            prices=re.findall(r'    ([\d,]+)    \S+    \(\d+ listings',plan)
            self.assertEqual(len(prices),len(ids))
            bz=float(re.search(r'instant-buy    ([\d,.]+)',plan)[1].replace(',',''))
            shop=plan.split('Merchants\n')[1].split('Bazaar')[0]
            merchant=sum(float(x.replace(',','')) for x in re.findall(r'    ([\d,.]+)\n',shop))
            total=float(plan.strip().splitlines()[0].split()[-2].replace(',',''))
            self.assertAlmostEqual(total,bz+merchant+sum(int(x.replace(',','')) for x in prices),places=1)
