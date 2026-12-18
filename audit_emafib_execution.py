"""Offline execution checks for the frozen EURUSD candidate. Never contacts MT5."""
from collections import Counter
from datetime import datetime,timedelta
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np

from research_emafib_fixed_wf import (BROKER, MODERN, DEST, OUT, Candidate, H4Sample, engine,
                                       run_sample, write_json)
from research_emafib_extended import bar_close_time
from risk.validation import floor_volume
from utils.strategy_state import StrategyCheckpoint


def rounded(price):
    return round(round(round(price/.00001)*.00001,10),5)


def subtype(direction,entry,bid,spread):
    stop = entry>bid+spread if direction=='BUY' else entry<bid
    return 'STOP' if stop else 'LIMIT'


def fill_price(order,bar,spread):
    buy = order['direction']=='BUY'
    price = order['entry_price']
    offset = spread if buy else 0
    above = buy==(order['pending_type']=='STOP')
    if above:
        return max(bar.open+offset,price) if bar.high+offset>=price else None
    return min(bar.open+offset,price) if bar.low+offset<=price else None


class FridayCutoff(Candidate):
    """Sensitivity test only. Never close a filled position."""
    def generate_signal(self,b):
        sig = super().generate_signal(b)
        dt = bar_close_time(b)
        if b.timeframe!='H1' or dt.weekday()!=4 or dt.hour<20:
            return sig
        if sig and sig.direction=='CANCEL':
            return sig
        if sig:
            self.notify_proposal_rejected(sig)
        for order in self._orders.values():
            if order['symbol']==b.symbol and order['state']=='PENDING':
                return self._cancel_signal(b.symbol,b,order)
        return None


def audit(sample,stress,mode,path,prefix='',strategy=None):
    e = engine(stress)
    ex,st = e.execution,strategy or (FridayCutoff() if mode=='friday' else Candidate())
    place,cancel,check,process = ex.place_order,ex.cancel_pending_order,ex.check_fills,e.process_bar
    counts = Counter()
    records = {}
    restored = set()
    clock = {}
    if mode!='raw':
        # MT5Execution.signal_entry_price normalizes pending entries before sizing.
        def entry_price(signal):
            price = signal.entry_price
            assert abs((signal.take_profit-price)/(price-signal.stop_loss)-6)<1e-9
            return rounded(price)
        e.risk._entry_price = entry_price
    def checkpoint(strategy):
        return StrategyCheckpoint(path,[(strategy,['EURUSD'])],{'offline':True})
    save = checkpoint(st) if mode=='raw' else None
    def submit(**order):
        dt = order['signal_time']+timedelta(hours=1)
        assert order['order_type']=='PENDING' and order['entry_timeframe']=='H1' and order['tp_locked']
        assert dt==clock['now'] and not ex.get_open_positions()
        p,sl,tp = (order[k] for k in ('entry_price','sl','tp'))
        side = 1 if order['direction']=='BUY' else -1
        assert side*(p-sl)>=.0005-1e-12
        if mode=='raw':
            assert abs((tp-p)/(p-sl)-6)<1e-9
        assert order['setup_id'] and order['attempt_id']
        i = sample.time.searchsorted(np.datetime64(dt))
        bid,spread = ex._quotes['EURUSD'],ex._spread_price('EURUSD')
        kind = subtype(order['direction'],p,bid,spread)
        # At the next open only its opening bid can be observed, never H/L/C.
        if i<len(sample.time) and sample.time[i].item()==dt:
            next_kind = subtype(order['direction'],p,float(sample.o[i]),spread)
            counts['open_quote_flips'] += int(kind!=next_kind)
            if mode in ('open','friday'):
                kind = next_kind
        else:
            counts['missing_immediate_quote'] += 1
        if mode!='raw':
            for k in ('entry_price','sl','tp'):
                order[k] = rounded(order[k])
            loss = abs(order['entry_price']-order['sl'])*100000
            volume = floor_volume(min(order['lot_size'],order['risk_budget']/loss))
            counts['reduced_volume'] += int(volume<order['lot_size'])
            if not volume:
                counts['rejected_volume'] += 1
                return 0
            order['lot_size'] = volume
        ticket = place(**order)
        assert ticket
        pos = ex._pending[ticket]
        pos['pending_type'] = kind
        assert pos['submitted_time']==dt and pos['requested_rr']>=1
        assert abs(pos['entry_price']-pos['sl'])*100000*pos['lot_size']<=order['risk_budget']+1e-7
        counts[kind] += 1
        records[ticket] = dict(time=dt,kind=kind,**order)
        return ticket
    def cancel_pending(ticket):
        ok = cancel(ticket)
        assert ok and 'fill' not in records[ticket]
        records[ticket]['cancel'] = clock['now']
        counts['cancel'] += 1
        return ok
    def fills(bar):
        pend = next(iter(ex._pending.values()),None)
        expected = None
        if pend and bar.timeframe=='M5' and bar.timestamp>=pend['submitted_time']:
            expected = fill_price(pend,bar,ex._spread_price('EURUSD'))
        trades = check(bar)
        if pend:
            ticket = pend['ticket']
            assert (ticket not in ex._pending)==(expected is not None)
            if expected is not None:
                assert pend['entry_price']==expected and bar.timestamp>=pend['submitted_time']
                side = 1 if pend['direction']=='BUY' else -1
                risk = side*(expected-pend['sl'])
                rr = side*(pend['tp']-expected)/risk if risk>0 else None
                counts['filled'] += 1
                counts['gap'] += int(abs(expected-pend['requested_entry'])>1e-10)
                counts['invalid_rr'] += int(rr is None or rr<1)
                counts['below_5_pips'] += int(risk<.0005-1e-12)
                counts['risk_above_budget'] += int(pend['initial_risk']>pend['risk_budget']+1e-7)
                records[ticket].update(fill=expected,fill_bar=bar.timestamp,fill_rr=rr,
                                       risk_fraction=pend['initial_risk']/pend['risk_budget'])
        for t in trades:
            assert records[t['ticket']]['fill']==t['entry_price']
            assert t['open_time']<=t['close_time']<=sample.end
            counts['loss_above_budget'] += int(-t['pnl']>records[t['ticket']]['risk_budget']+1e-7)
            records[t['ticket']].update(close=t['close_time'],net_r=t['net_r'])
        return trades
    def step(bar):
        dt = bar_close_time(bar)
        assert clock.get('now',sample.start)<=dt<=sample.end
        clock['now'] = dt
        process(bar)
        assert len(ex.get_open_positions())<=1
        state = 'pending' if ex._pending else 'filled' if ex._positions else 'flat'
        if state not in restored and records and mode=='raw' and bar.timeframe=='H1':
            last = {('EURUSD','H1'):bar.timestamp}
            save.save(last)
            fresh = Candidate()
            assert checkpoint(fresh).load()==last
            # CSV Timestamps deserialize as equivalent Python datetimes.
            assert vars(fresh)==vars(st),[k for k,v in vars(st).items() if vars(fresh)[k]!=v]
            st.__dict__.update(vars(fresh))
            restored.add(state)
    ex.place_order,ex.cancel_pending_order,ex.check_fills,e.process_bar = submit,cancel_pending,fills,step
    row,ts = run_sample(sample,stress,e,st)
    assert counts['filled']==len(ts)+row['open_positions']
    assert len(records)==counts['cancel']+counts['filled']+row['pending']
    if mode=='raw':
        assert restored=={'pending','filled','flat'},restored
        old = json.loads((OUT/'management'/'trades'/f'broker_fixed_0.0025_{int(stress)}.json').read_text())
        def signature(t):
            return tuple(str(t[k]) for k in ('open_time','close_time','direction','entry_price','exit_price','net_r'))
        assert [signature(t) for t in ts]==[signature(t) for t in old]
    tag = f'{prefix}{mode}_{int(stress)}'
    write_json(DEST/f'orders_{tag}.json',records)
    write_json(DEST/f'trades_{tag}.json',ts)
    worst = max(-t['pnl']/records[t['ticket']]['risk_budget'] for t in ts)
    through = sum((t['exit_price']-t['sl'])*(1 if t['direction']=='BUY' else -1)<-1e-9 for t in ts)
    return dict(**row,counts=dict(counts),restored=sorted(restored),
                worst_budget_multiple=worst,exits_beyond_stop=through)


def weekend():
    results = {}
    for label,period in [('full',MODERN)]+[(str(y),(datetime(y,1,1),min(datetime(y+2,1,1),MODERN[1])))
                                           for y in (2021,2023,2025)]:
        sample = H4Sample(period,BROKER)
        for mode in (['friday'] if label=='full' else ['open','friday']):
            for stress in (False,True):
                tag = f'{label}_{mode}_{int(stress)}'
                row = audit(sample,stress,mode,None,label+'_')
                results[tag] = row
                print(tag,row['total_r'],row['counts']['gap'],flush=True)
                write_json(DEST/'weekend.json',results)


def run():
    sample = H4Sample(MODERN,BROKER)
    rows = {}
    with TemporaryDirectory() as tmp:
        for mode in ('raw','rounded','open'):
            for stress in (False,True):
                row = audit(sample,stress,mode,Path(tmp)/'state.json')
                rows[f'{mode}_{int(stress)}'] = row
                print(mode,stress,row['total_r'],row['counts'],flush=True)
                write_json(DEST/'audit.json',rows)


if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    run()
    weekend()
