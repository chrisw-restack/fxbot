"""Research-only partial and trailing exits with fresh strategy callbacks and dynamic sizing."""
import json
import logging
import numpy as np
from backtest_engine import BacktestEngine
from research_emafib_portfolio import DEST, RATES, Candidate
from research_emafib_filters import KEY, BROKER, MODERN, OUT, metrics, write_json, config, bar_close_time, rollover_units
from research_emafib_h4 import H4Sample, replay
from research_emafib_neighbours import other_feeds
from risk.validation import floor_volume

MODES = ('fixed','partial2','partial3','trail3','trail4')


def manage(ex,mode,stress):
    """EURUSD only. Aggregate legs on final close for strategy feedback and closed balance."""
    original = ex._check_sl_tp

    def check(pos,bar,intrabar=False):
        symbol = pos['symbol']
        assert symbol=='EURUSD'
        entry = pos['entry_price']
        stop = pos.setdefault('_original_sl',pos['sl'])
        risk = abs(entry-stop)
        side = 1 if pos['direction']=='BUY' else -1
        lots = pos['lot_size']
        assert risk>0 and pos['initial_risk']>0
        ask = ex._spread_price(symbol) if side<0 else 0
        best = (bar.close if intrabar else bar.high if side>0 else bar.low)+ask
        opening = bar.open+ask
        t = original(pos,bar,intrabar)
        if mode.startswith('partial') and 'banked' not in pos:
            target = int(mode[-1])
            fraction = floor_volume(lots/2)/lots
            # Stop has priority unless a gap opened past the first target.
            if (fraction and side*(best-entry)>=target*risk and
                (not t or t['exit_reason']=='WIN' or (not intrabar and side*(opening-entry)>=target*risk))):
                pos['banked'] = fraction,target,bar_close_time(bar)
        if not t:
            if mode.startswith('trail') and side*(best-entry)>=int(mode[-1])*risk:
                new_stop = best-side*2*risk
                if side*(new_stop-pos['sl'])>0:
                    pos['sl'] = new_stop
                    pos['trailed'] = True
            return None
        part,target,when = pos.get('banked',(0,0,t['close_time']))
        t.update(partial=part,partial_time=when if part else None,trailed=pos.get('trailed',False))
        if part:
            t['pnl'] += part*(target*t['initial_risk']-t['pnl']-ex._commission(symbol)*lots)
            t['gross_r'] = part*target+(1-part)*t['gross_r']
        if stress:
            units = part*rollover_units(t['open_time'],when)+(1-part)*rollover_units(t['open_time'],t['close_time'])
            t['extra_cost'] = (.4+.5*units)*lots*ex.pip_value(symbol,t['exit_price'])
            t['pnl'] -= t['extra_cost']
        t['net_r'] = t['r_multiple'] = t['pnl']/t['initial_risk']
        t['result'] = 'WIN' if t['pnl']>0 else 'LOSS' if t['pnl']<0 else 'BE'
        return t

    ex._check_sl_tp = check


def account(trades):
    values = np.r_[10000.,10000+np.cumsum([t['pnl'] for t in trades])]
    return dict(balance=float(values[-1]),return_pct=float(values[-1]/100-100),
                dd_pct=float(100*(1-values/np.maximum.accumulate(values)).max()))


def trial(sample,name,mode,rate,stress):
    engine = BacktestEngine(rr_ratio=6,risk_pct_overrides={Candidate.NAME:rate})
    manage(engine.execution,mode,stress)
    ts,exp = replay(sample,sample.bars,KEY,'H4','H1',stress,engine=engine)
    assert abs(account(ts)['balance']-engine.execution.get_account_balance())<1e-6
    if mode=='fixed' and rate==.005:
        reference = json.loads((OUT/'neighbours'/'trades'/f'{name}_2_0.625_-6.json').read_text())
        prior = reference['variable']['combined'] if stress else reference['standard']
        assert abs(metrics(ts)['total_r']-prior['total_r'])<1e-6,(name,metrics(ts),prior)
    tag = f'{name}_{mode}_{rate}_{int(stress)}'
    write_json(DEST/'trades'/f'{tag}.json',ts)
    row = dict(source=name,mode=mode,rate=rate,stress=stress,**metrics(ts),**account(ts),exposure=exp,
               changed=sum(bool(t['partial'] or t['trailed']) for t in ts))
    print(tag,round(row['total_r'],2),round(row['max_dd_r'],2),round(row['balance'],2),flush=True)
    return row


def run():
    rows = []
    for name,period,source in [('broker',MODERN,BROKER),*other_feeds()]:
        sample = H4Sample(period,source)
        cases = [(m,.005,s) for s in (False,True) for m in MODES] if name=='broker' else [
            (m,.005,True) for m in MODES]
        if name=='broker':
            cases.extend(('fixed',r,s) for r in RATES[:2] for s in (False,True))
        elif name=='ticks':
            cases.extend(('fixed',r,True) for r in RATES[:2])
        for mode,rate,stress in cases:
            rows.append(trial(sample,name,mode,rate,stress))
            write_json(DEST/'exits.json',rows)


if __name__=='__main__':
    logging.disable(logging.CRITICAL)
    run()
