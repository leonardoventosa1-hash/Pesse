import importlib.util
from pathlib import Path
from datetime import datetime, timedelta, timezone
import unittest
spec = importlib.util.spec_from_file_location("retention", Path(__file__).with_name("backup-retention.py"))
retention = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retention)
NOW = datetime(2026,12,9,6,tzinfo=timezone.utc)
def item(days, verified=True):
    t = NOW - timedelta(days=days)
    return {"name":t.strftime("pesse-%Y%m%d-%H%M%S.tar.gz.age"),"verified":verified,"id":str(days)}
class Safety(unittest.TestCase):
    def test_recent_and_anchors(self):
        items=[item(i) for i in range(800)]
        remove=set(retention.plan(items,NOW))
        self.assertTrue(remove)
        self.assertFalse(remove & {str(i) for i in range(7)})
        for year in (2024,2025,2026):
            self.assertTrue(any((NOW-timedelta(days=i)).year==year and str(i) not in remove for i in range(800)))
    def test_stale_or_single_copy(self):
        self.assertEqual(retention.plan([item(3),item(4),item(100)],NOW),[])
        self.assertEqual(retention.plan([item(0)],NOW),[])
    def test_unverified_and_unmanaged(self):
        items=[item(i) for i in range(90)]+[item(100,False),{"name":"family.zip","id":"other","verified":True}]
        remove=retention.plan(items,NOW)
        self.assertNotIn("100",remove)
        self.assertNotIn("other",remove)
    def test_duplicates(self):
        with self.assertRaises(ValueError):
            retention.plan([item(0),item(0)],NOW)
if __name__=="__main__":
    unittest.main()
