"""Closed-trade metrics and Markdown tables for historical research reports."""


def metrics(trades):
    trades = sorted(trades, key=lambda t: (t['close_time'], t['symbol'], t['ticket']))
    rs = [t['net_r'] for t in trades]
    profit, loss = sum(r for r in rs if r > 0), -sum(r for r in rs if r < 0)
    total = peak = dd = 0.0
    wins = losses = max_wins = max_losses = 0
    for r in rs:
        total += r
        peak = max(peak, total)
        dd = max(dd, peak-total)
        wins = wins+1 if r > 0 else 0
        losses = losses+1 if r < 0 else 0
        max_wins, max_losses = max(max_wins, wins), max(max_losses, losses)
    return dict(trades=len(rs), win_rate=100*sum(r > 0 for r in rs)/len(rs) if rs else None,
                total_r=total, profit_factor=profit/loss if loss else None,
                expectancy=total/len(rs) if rs else None, max_dd_r=dd,
                max_win_streak=max_wins, max_loss_streak=max_losses)


def table(rows):
    lines = ['| Case | Trades | Win % | Net R | PF | R/trade | Max DD R | Win/loss streak |',
             '|---|---:|---:|---:|---:|---:|---:|---:|']
    def f(value, n=2):
        return 'n/a' if value is None else f'{value:.{n}f}'

    for label, m in rows:
        lines.append(f"| {label} | {m['trades']} | {f(m['win_rate'])} | {m['total_r']:+.2f} | {f(m['profit_factor'])} | {f(m['expectancy'],3)} | {m['max_dd_r']:.2f} | {m['max_win_streak']} / {m['max_loss_streak']} |")
    return '\n'.join(lines)
