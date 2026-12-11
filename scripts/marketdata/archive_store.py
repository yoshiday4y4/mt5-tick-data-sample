"""Convert archive-style quote rows and aggregate minute bars."""

import json
import os
import uuid
from pathlib import Path

import numpy as np
import pandas as pd

COLS = ['<DATE>', '<TIME>', '<BID>', '<ASK>', '<LAST>', '<VOLUME>']


def save(path, obj):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.pending-' + uuid.uuid4().hex)
    with tmp.open('x', encoding='utf8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False); f.flush(); os.fsync(f.fileno())
    try: os.link(tmp, path)
    finally: tmp.unlink()
    return path

def native_to_utc(values):
    x = pd.Series(pd.to_datetime(values, unit='ms')) - pd.Timedelta(hours=7)
    u = x.dt.tz_localize('America/New_York', ambiguous='NaT', nonexistent='NaT').dt.tz_convert('UTC')
    return u.dt.tz_localize(None).to_numpy(dtype='datetime64[ms]').astype('int64'), u.isna().to_numpy()

def month_bounds(month):
    a = pd.Timestamp(month+'-01', tz='Asia/Tokyo'); b = a + pd.offsets.MonthBegin(1)
    return int(a.timestamp()*1000), int(b.timestamp()*1000)

def convert(raw, offset):
    if list(raw.columns) != COLS: raise ValueError('CSV schema changed; do not guess')
    # Preserve original six textual columns, including blank LAST/VOLUME. No forward filling.
    native = pd.to_datetime(raw['<DATE>']+' '+raw['<TIME>'], format='%Y.%m.%d %H:%M:%S.%f', errors='raise').to_numpy(dtype='datetime64[ms]').astype('int64')
    utc, bad_clock = native_to_utc(native)
    out = raw.rename(columns={c: 'raw_'+c[1:-1].lower() for c in COLS}).copy()
    out.insert(0, 'source_seq', np.arange(offset, offset+len(raw), dtype='int64'))
    out['time_msc'] = native; out['utc_msc'] = utc
    out['bid'] = pd.to_numeric(raw['<BID>'], errors='raise').astype('float64')
    out['ask'] = pd.to_numeric(raw['<ASK>'], errors='raise').astype('float64')
    out['mid'] = (out.bid+out.ask)/2
    return out, bad_clock

def m1_chunk(x):
    key = (x.time_msc//60000)*60000
    pieces = []
    for price in ['bid','ask','mid']:
        a = x.groupby(key, sort=False)[price].agg(['first','max','min','last'])
        a.columns = [price+'_'+n for n in ['open','high','low','close']]; pieces.append(a)
    a = pd.concat(pieces, axis=1)
    a['quote_count'] = x.groupby(key, sort=False).size()
    a.index.name = 'bar_start_msc'
    return a.reset_index()

def combine_m1(parts):
    if not parts: return pd.DataFrame()
    x = pd.concat(parts, ignore_index=True)
    agg = {'quote_count':'sum'}
    for price in ['bid','ask','mid']:
        agg.update({price+'_open':'first',price+'_high':'max',price+'_low':'min',price+'_close':'last'})
    return x.groupby('bar_start_msc', sort=True, as_index=False).agg(agg)

def missing_intervals(observed, lo, hi):
    # Candidate gaps only: weekdays are not proof of trading on holidays/maintenance.
    start = pd.Timestamp(lo, unit='ms', tz='UTC').tz_convert('America/New_York').tz_localize(None)+pd.Timedelta(hours=7)
    end = pd.Timestamp(hi, unit='ms', tz='UTC').tz_convert('America/New_York').tz_localize(None)+pd.Timedelta(hours=7)
    clock = pd.date_range(start, end, inclusive='left', freq='min')
    clock = clock[clock.dayofweek<5]
    expected = clock.to_numpy(dtype='datetime64[ms]').astype('int64')
    missing = np.setdiff1d(expected, observed)
    intervals=[]
    for group in np.split(missing, np.flatnonzero(np.diff(missing)!=60000)+1) if len(missing) else []:
        intervals.append(dict(NativeStart=pd.Timestamp(int(group[0]),unit='ms').isoformat(),
            NativeEndExclusive=pd.Timestamp(int(group[-1])+60000,unit='ms').isoformat(), Minutes=len(group),
            Interpretation='Candidate no-quote interval; holiday/maintenance/thin market not adjudicated'))
    return len(expected), len(missing), intervals
