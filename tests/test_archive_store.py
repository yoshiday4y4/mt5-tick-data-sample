import importlib.util,tempfile,unittest
from pathlib import Path
import numpy as np
import pandas as pd
SPEC=importlib.util.spec_from_file_location('archive_adapter',Path(__file__).resolve().parents[1]/'scripts/marketdata/archive_store.py')
a=importlib.util.module_from_spec(SPEC);SPEC.loader.exec_module(a)

class ArchiveTests(unittest.TestCase):
    def raw(self):
        return pd.DataFrame([['2025.01.06','00:00:00.000','150.000','150.010','',''],
                             ['2025.01.06','00:00:00.000','150.005','150.015','',''],
                             ['2025.01.06','00:00:59.999','150.002','150.012','','']],columns=a.COLS)
    def test_original_fields_and_order_same_ms(self):
        x,bad=a.convert(self.raw(),7)
        self.assertFalse(bad.any());self.assertEqual(x.source_seq.tolist(),[7,8,9]);self.assertEqual(x.time_msc.iloc[0],x.time_msc.iloc[1]);self.assertEqual(x.raw_last.tolist(),['','','']);self.assertNotIn('flags',x)
    def test_clock_milliseconds_and_us_dst(self):
        x,bad=a.convert(self.raw(),0)
        self.assertEqual(int(x.utc_msc.iloc[0]),int(pd.Timestamp('2025-01-05T22:00Z').timestamp()*1000))
        raw=self.raw();raw['<DATE>']='2025.07.07';y,bad=a.convert(raw,0)
        self.assertEqual(int(y.utc_msc.iloc[0]),int(pd.Timestamp('2025-07-06T21:00Z').timestamp()*1000))
    def test_jst_month_not_native_month(self):
        lo,hi=a.month_bounds('2016-09');self.assertEqual(lo,int(pd.Timestamp('2016-08-31T15:00Z').timestamp()*1000));self.assertEqual(hi,int(pd.Timestamp('2016-09-30T15:00Z').timestamp()*1000))
    def test_m1_split_at_batch_boundary_not_lost(self):
        x,_=a.convert(self.raw(),0);bars=a.combine_m1([a.m1_chunk(x.iloc[:2]),a.m1_chunk(x.iloc[2:])]);self.assertEqual(len(bars),1);self.assertEqual(int(bars.quote_count.iloc[0]),3);self.assertEqual(bars.bid_high.iloc[0],150.005);self.assertEqual(bars.bid_close.iloc[0],150.002)
    def test_bad_schema_refused(self):
        with self.assertRaises(ValueError):a.convert(self.raw().drop(columns=['<ASK>']),0)
    def test_no_price_or_negative_clipping(self):
        raw=self.raw();raw.loc[0,'<BID>']='-1';x,_=a.convert(raw,0);self.assertEqual(x.bid.iloc[0],-1)
    def test_weekend_not_flagged_as_expected_trading(self):
        lo=int(pd.Timestamp('2025-01-04T00:00Z').timestamp()*1000);hi=int(pd.Timestamp('2025-01-04T01:00Z').timestamp()*1000)
        expected,missing,_=a.missing_intervals(np.array([],dtype='int64'),lo,hi);self.assertEqual(expected,0);self.assertEqual(missing,0)
    def test_immutable_publication(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'x.json';a.save(p,{'a':1})
            with self.assertRaises(FileExistsError):a.save(p,{'a':2})

if __name__=='__main__':unittest.main()
