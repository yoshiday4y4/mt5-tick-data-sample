"""Validate quote sequences and derive completed bars from supplied data."""

import datetime as dt
import json
import os
import uuid
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

UTC = dt.timezone.utc
MAXIMUM_UNEXPLAINED_GAP_SECONDS = 300


def iso(t):return t.isoformat()

def clean(x):
 if isinstance(x,dict):return {str(k):clean(v) for k,v in x.items()}
 if isinstance(x,(list,tuple)):return [clean(v) for v in x]
 if isinstance(x,np.generic):return x.item()
 if isinstance(x,Path):return str(x)
 return x

def immutable_json(p,x):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
 pending=p.parent/(p.name+'.pending-'+uuid.uuid4().hex)
 with pending.open('x',encoding='utf8') as f:
  json.dump(clean(x),f,ensure_ascii=False,indent=2,allow_nan=False);f.flush();os.fsync(f.fileno())
 try:os.link(pending,p) # Atomic publication; fails if destination already exists.
 finally:pending.unlink()
 return p

def successful(status):return status['ErrorCode']==1 and status['Count'] is not None

def market_open(t):
 # t is the native broker clock encoded using epoch arithmetic, not true UTC.
 n=(t.replace(tzinfo=None)-dt.timedelta(hours=7)).replace(tzinfo=ZoneInfo('America/New_York'));w=n.weekday()
 return w<4 or (w==4 and n.hour<17) or (w==6 and n.hour>=17)

def utc_column(values):
 wall=pd.to_datetime(pd.Series(values),unit='ms')-pd.Timedelta(hours=7)
 utc=wall.dt.tz_localize('America/New_York',ambiguous='NaT',nonexistent='NaT').dt.tz_convert('UTC')
 return utc.dt.tz_localize(None).to_numpy(dtype='datetime64[ms]').astype('int64'),bool(utc.isna().any())

def gap_audit(t):
 out=[]
 for i in np.flatnonzero(np.diff(t)>MAXIMUM_UNEXPLAINED_GAP_SECONDS*1000):
  lo=dt.datetime.fromtimestamp(int(t[i])/1000,UTC);hi=dt.datetime.fromtimestamp(int(t[i+1])/1000,UTC)
  probe=lo+dt.timedelta(minutes=5);opened=False
  while probe<hi:
   if market_open(probe):opened=True;break
   probe+=dt.timedelta(minutes=5)
  if opened:out.append(dict(From=iso(lo),To=iso(hi),Seconds=(hi-lo).total_seconds(),Reason='Within indicative NY FX week; holidays/maintenance require evidence adjudication'))
 return out

def validate_ticks(ticks,rates,begin,end,repeated,provisional=False):
 q=dict(Status='UNVERIFIED',Reasons=[],Rows=len(ticks),RepeatEquivalent=repeated,Provisional=provisional)
 if len(ticks)==0:
  fully_closed=all(not market_open(dt.datetime.fromtimestamp(v/1000,UTC)) for v in range(begin,end,3600000))
  closed=fully_closed and repeated and rates is not None and len(rates[(rates['time']>=begin//1000)&(rates['time']<end//1000)])==0
  q.update(Status='VERIFIED' if closed and not provisional else ('PARTIAL' if provisional else 'UNAVAILABLE'),ClosedSession=closed,Reasons=['Confirmed empty request and M1 on full standard FX weekend day'] if closed else ['NO_TICKS; does not mean a zero-profit trading day']);return q
 names=set(ticks.dtype.names or [])
 if not {'time','time_msc','bid','ask','flags','last','volume','volume_real'}<=names:raise ValueError('Incomplete original MqlTick fields')
 order=bool(np.all(np.diff(ticks['time_msc'])>=0));inside=bool(np.all((ticks['time_msc']>=begin)&(ticks['time_msc']<end)));finite=bool(np.all(np.isfinite(ticks['bid'])) and np.all(np.isfinite(ticks['ask'])))
 invalid=int(np.sum((ticks['bid']<=0)|(ticks['ask']<ticks['bid'])|(ticks['ask']<=0)))
 q.update(FirstMsc=int(ticks['time_msc'][0]),LastMsc=int(ticks['time_msc'][-1]),Ordered=order,WithinHalfOpenRange=inside,InvalidQuotes=invalid,Finite=finite,SameMillisecondAdjacent=int(np.sum(np.diff(ticks['time_msc'])==0)),ExactAdjacentDuplicates=int(np.sum(ticks[1:]==ticks[:-1])),MedianSpread=float(np.median(ticks['ask']-ticks['bid'])),MaxSpread=float(np.max(ticks['ask']-ticks['bid'])))
 if not order or not inside or not finite or invalid:q['Reasons'].append('INVALID_QUOTES_ORDER_OR_RANGE')
 gaps=gap_audit(ticks['time_msc']);q['IntradayGaps']=gaps
 if gaps:q['Reasons'].append('UNEXPLAINED_INTRADAY_GAPS')
 # Inspect boundary gaps too; no missing first/last hours hidden by intra-array checks.
 for a,b in [(begin,int(ticks['time_msc'][0])),(int(ticks['time_msc'][-1]),end-1)]:
  if b-a>300000 and gap_audit(np.array([a,b],dtype='int64')):q['Reasons'].append('BOUNDARY_COVERAGE_GAP')
 if rates is None or len(rates)==0:q['Reasons'].append('M1_UNAVAILABLE')
 else:
  minute=ticks['time_msc']//60000*60;st=np.r_[0,np.flatnonzero(np.diff(minute))+1];en=np.r_[st[1:],len(ticks)];key=minute[st];r=rates[(rates['time']>=begin//1000)&(rates['time']<end//1000)]
  ix=np.searchsorted(key,r['time']);ok=ix<len(key);ok[ok]=key[ix[ok]]==r['time'][ok];ri=np.flatnonzero(ok);ti=ix[ok]
  real=np.column_stack([ticks['bid'][st[ti]],np.maximum.reduceat(ticks['bid'],st)[ti],np.minimum.reduceat(ticks['bid'],st)[ti],ticks['bid'][en[ti]-1]])
  exp=np.column_stack([r[k][ri] for k in ['open','high','low','close']]);bad=np.any(np.abs(real-exp)>1e-9,axis=1)
  bid_updates=np.add.reduceat(((ticks['flags']&2)>0).astype('int64'),st)
  q.update(M1Rows=len(r),M1MissingTickMinutes=int((~ok).sum()),M1OHLCMismatch=int(bad.sum()),TicksOutsideM1Minutes=int(np.sum(~np.isin(key,r['time']))),TickCountMismatchMinutes=int(np.sum((en-st)[ti]!=r['tick_volume'][ri])),BidFlagVolumeMismatchMinutes=int(np.sum(bid_updates[ti]!=r['tick_volume'][ri])))
  if (~ok).any() or bad.any() or q['TicksOutsideM1Minutes']:q['Reasons'].append('M1_TICK_INCONSISTENCY')
  # Native M1 volume counts Bid updates; COPY_TICKS_ALL also includes Ask-only
  # records. Retain them all, record both counts, require at least one exact mode.
  if q['TickCountMismatchMinutes'] and q['BidFlagVolumeMismatchMinutes']:q['Reasons'].append('M1_TICK_VOLUME_INCONSISTENCY')
  q['M1VolumeMode']='ALL_RECORDS' if not q['TickCountMismatchMinutes'] else ('BID_FLAG_UPDATES' if not q['BidFlagVolumeMismatchMinutes'] else 'MISMATCH')
 if not repeated:q['Reasons'].append('REPEAT_NOT_CONFIRMED')
 if provisional:q['Reasons'].append('UNFINISHED_MONTH_PROVISIONAL')
 q['Status']='PARTIAL' if q['Reasons'] else 'VERIFIED'
 q['Proof']='Direct CopyTicksRange from isolated native demo terminal, successful API receipts, original fields/order retained. Repeat is a separate API call to SAME isolated terminal/cache, not independent broker feed proof. M1 match alone never proves provenance.'
 return q

class FormalDataError(RuntimeError):pass

def bars(ticks,tf,*,known_until_msc=None):
 if ticks.attrs.get('UnalignedArchiveBatch'):raise FormalDataError('Archive batch can split bars. Use archive_store.derive_bars with frozen Snapshot; never discard batch-boundary ticks')
 if tf not in ['M1','M5','H1','H4']:raise ValueError('Unsupported fixed timeframe')
 seconds={'M1':60,'M5':300,'H1':3600,'H4':14400}[tf]
 known_until_msc=known_until_msc if known_until_msc is not None else ticks.attrs.get('EndExclusiveMsc')
 if known_until_msc is None:raise FormalDataError('Known clock required to avoid unfinished/future bars')
 visible=ticks[ticks.time_msc<known_until_msc];g=visible.groupby(visible.time_msc//(seconds*1000),sort=False)
 x=g.bid.agg(['first','max','min','last','size']);x.columns=['open','high','low','close','quote_count']
 bid_flags=pd.Series(((visible['flags'].to_numpy()&2)>0).astype('int64'),index=visible.index);x['tick_volume']=bid_flags.groupby(visible.time_msc//(seconds*1000),sort=False).sum()
 x.index=x.index*seconds*1000;x=x[(x.index+seconds*1000<=known_until_msc)&(x.index>=ticks.attrs.get('BeginInclusiveMsc',-1))];x.index.name='bar_start_msc';x.attrs.update(ticks.attrs,Timeframe=tf,EmptyBarsFilled=False,KnownUntilMsc=known_until_msc,VolumePolicy='tick_volume=Bid flag updates; quote_count=all original records');return x
