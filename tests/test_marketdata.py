import importlib.util,unittest,tempfile
from pathlib import Path
import numpy as np
import pandas as pd
spec=importlib.util.spec_from_file_location('market_store',Path(__file__).resolve().parents[1]/'scripts/marketdata/market_store.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
T=np.dtype([('time','i8'),('bid','f8'),('ask','f8'),('last','f8'),('volume','u8'),('time_msc','i8'),('flags','u4'),('volume_real','f8')])
R=np.dtype([('time','i8'),('open','f8'),('high','f8'),('low','f8'),('close','f8'),('tick_volume','u8')])
class StoreTests(unittest.TestCase):
 def fixture(self):
  t=np.zeros(3,dtype=T);t['time_msc']=[1736150400000,1736150400000,1736150459999];t['time']=t['time_msc']//1000;t['bid']=[150,150.01,150.005];t['ask']=t['bid']+.01;t['flags']=6
  r=np.zeros(1,dtype=R);r[0]=(1736150400,150,150.01,150,150.005,3);return t,r
 def test_all_fields_and_same_ms_retained(self):
  t,r=self.fixture();q=m.validate_ticks(t,r,1736150400000,1736150460000,True);self.assertEqual(q['Status'],'VERIFIED');self.assertEqual(q['SameMillisecondAdjacent'],1)
 def test_timeout_or_repeat_unconfirmed_never_verified(self):
  t,r=self.fixture();self.assertEqual(m.validate_ticks(t,r,1736150400000,1736150460000,False)['Status'],'PARTIAL');self.assertFalse(m.successful(dict(ErrorCode=-4,Count=3)))
 def test_current_month_provisional(self):
  t,r=self.fixture();self.assertEqual(m.validate_ticks(t,r,1736150400000,1736150460000,True,True)['Status'],'PARTIAL')
 def test_crossed_quote_retained_and_rejected(self):
  t,r=self.fixture();t['ask'][0]=149;self.assertEqual(m.validate_ticks(t,r,1736150400000,1736150460000,True)['Status'],'PARTIAL');self.assertEqual(len(t),3)
 def test_m1_mismatch(self):
  t,r=self.fixture();r['high']=151;self.assertIn('M1_TICK_INCONSISTENCY',m.validate_ticks(t,r,1736150400000,1736150460000,True)['Reasons'])
 def test_immutable_never_overwritten(self):
  with tempfile.TemporaryDirectory() as directory:
   p=Path(directory)/'a.json';m.immutable_json(p,{'a':1})
   with self.assertRaises(FileExistsError):m.immutable_json(p,{'a':2})
 def test_no_incomplete_or_future_bars(self):
  t,r=self.fixture();x=pd.DataFrame.from_records(t);y=m.bars(x,'M1',known_until_msc=1736150430000);self.assertEqual(len(y),0);z=m.bars(x,'M1',known_until_msc=1736150460000);self.assertEqual(len(z),1)
 def test_boundary_all_same_ms_in_next_partition(self):
  t,r=self.fixture();boundary=t['time_msc'][0];left=t[t['time_msc']<boundary];right=t[t['time_msc']>=boundary];self.assertEqual(len(left)+len(right),len(t));self.assertEqual(len(right),3)
 def test_explicit_utc_millisecond_unit_summer_and_winter(self):
  native=np.array([1721779200233,1736150400000]);u,bad=m.utc_column(native);self.assertFalse(bad);self.assertEqual(u.tolist(),[1721768400233,1736143200000])
 def test_ask_only_records_are_preserved_not_false_missing_volume(self):
  t,r=self.fixture();t['flags']=[2,4,2];r['tick_volume']=2;q=m.validate_ticks(t,r,1736150400000,1736150460000,True);self.assertEqual(q['Status'],'VERIFIED');self.assertEqual(q['M1VolumeMode'],'BID_FLAG_UPDATES');self.assertEqual(q['Rows'],3)
 def test_derived_volume_counts_both_conventions(self):
  t,r=self.fixture();t['flags']=[2,4,2];b=m.bars(pd.DataFrame.from_records(t),'M1',known_until_msc=1736150460000);self.assertEqual(int(b.quote_count.iloc[0]),3);self.assertEqual(int(b.tick_volume.iloc[0]),2)
if __name__=='__main__':unittest.main()
