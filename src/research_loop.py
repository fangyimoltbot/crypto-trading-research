import os, json, time, random
from datetime import datetime, timezone
from statistics import mean

from jesse.research import import_candles, get_candles, backtest

ROOT = os.path.dirname(os.path.dirname(__file__))
REPORTS = os.path.join(ROOT, 'reports')
os.makedirs(REPORTS, exist_ok=True)
LOG = os.path.join(ROOT, 'research_log.md')

EXCHANGE = 'Binance Perpetual Futures'
SYMBOL = 'BTC-USDT'
TIMEFRAME = '1h'
START_DATE = '2024-01-01'


def now_utc():
    return datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%SZ')


def append_log(text):
    with open(LOG, 'a') as f:
        f.write(text + '\n')


def ensure_data():
    append_log(f"\n## [{now_utc()}] Data bootstrap")
    try:
        msg = import_candles(EXCHANGE, SYMBOL, START_DATE, show_progressbar=False)
        append_log(f"- import_candles: {msg}")
    except Exception as e:
        append_log(f"- import_candles warning: {e}")


def sample_hp(base=None):
    if base is None:
        return {
            'fast': random.choice([13,21,34,55]),
            'slow': random.choice([89,144,200]),
            'rsi_period': random.choice([10,14,18]),
            'rsi_bull': random.choice([50,52,55,58]),
            'rsi_bear': random.choice([42,45,48,50]),
            'adx_period': random.choice([10,14,21]),
            'adx_min': random.choice([16,20,24,28]),
            'bb_period': random.choice([18,20,24]),
            'bb_dev': random.choice([1.8,2.0,2.2,2.5]),
            'atr_period': random.choice([10,14,21]),
            'atr_stop': random.choice([1.2,1.6,2.0,2.4]),
            'atr_take': random.choice([1.8,2.2,2.6,3.0,3.6]),
            'risk': random.choice([0.008,0.01,0.012,0.015]),
            'cooldown': random.choice([0,1,2,3,4]),
        }
    hp = dict(base)
    k = random.choice(list(hp.keys()))
    hp[k] = sample_hp()[k]
    if hp['fast'] >= hp['slow']:
        hp['fast'] = min(hp['fast'], hp['slow'] - 5)
    return hp


def metrics_score(m):
    net = float(m.get('net_profit_percentage') or -999)
    sharpe = float(m.get('sharpe') or -3)
    dd = abs(float(m.get('max_drawdown') or 100))
    trades = float(m.get('total') or 0)
    if trades < 15:
        return -999
    return net + (sharpe * 8) - (dd * 0.35)


def run_backtest(hp):
    end_ts = int(time.time() * 1000)
    start_ts = end_ts - (1000 * 60 * 60 * 24 * 420)  # ~14 months
    candles, warmup = get_candles(EXCHANGE, SYMBOL, TIMEFRAME, start_ts, end_ts, warmup_candles_num=600, caching=True)

    config = {
        'starting_balance': 10000,
        'fee': 0.0005,
        'type': 'futures',
        'futures_leverage': 2,
        'futures_leverage_mode': 'cross',
        'exchange': EXCHANGE,
        'warm_up_candles': 600
    }
    routes = [{'exchange': EXCHANGE, 'symbol': SYMBOL, 'timeframe': TIMEFRAME, 'strategy': 'RegimeMomentum'}]
    data_routes = []
    cdict = {'Binance Perpetual Futures-BTC-USDT': {'exchange': EXCHANGE, 'symbol': SYMBOL, 'candles': candles}}
    wdict = {'Binance Perpetual Futures-BTC-USDT': {'exchange': EXCHANGE, 'symbol': SYMBOL, 'candles': warmup}}

    res = backtest(config, routes, data_routes, cdict, warmup_candles=wdict, hyperparameters=hp, fast_mode=True)
    m = res.get('metrics', {})
    return {
        'hp': hp,
        'metrics': {
            'net_profit_percentage': m.get('net_profit_percentage'),
            'win_rate': m.get('win_rate'),
            'max_drawdown': m.get('max_drawdown'),
            'sharpe': m.get('sharpe'),
            'total': m.get('total'),
        }
    }


def main():
    random.seed(42)
    ensure_data()

    if not os.path.exists(LOG):
        with open(LOG, 'w') as f:
            f.write('# Crypto Trading Research Log\n')
            f.write('- Framework: Jesse\n- Market: Binance Perpetual Futures BTC-USDT 1h\n')

    append_log(f"\n## [{now_utc()}] 1-hour autonomous loop start")
    deadline = time.time() + 3600

    # initial population
    population = [sample_hp() for _ in range(10)]
    history = []
    best = None

    iter_no = 0
    while time.time() < deadline:
        iter_no += 1
        append_log(f"\n### Iteration {iter_no} @ {now_utc()}")
        candidates = []

        # exploit around top + explore fresh
        seeds = []
        if best:
            seeds.extend([best['hp']] * 4)
            seeds.extend([sample_hp(best['hp']) for _ in range(6)])
        seeds.extend(population[:4])
        seeds.extend([sample_hp() for _ in range(6)])

        for hp in seeds:
            try:
                out = run_backtest(hp)
                score = metrics_score(out['metrics'])
                out['score'] = score
                candidates.append(out)
            except Exception as e:
                append_log(f"- backtest error: {e}")

        if not candidates:
            append_log('- no valid candidates this round')
            continue

        candidates.sort(key=lambda x: x['score'], reverse=True)
        top = candidates[:5]
        population = [x['hp'] for x in top]
        if best is None or top[0]['score'] > best['score']:
            best = top[0]
            append_log(f"- New best found: score={best['score']:.3f} metrics={best['metrics']} hp={best['hp']}")
        else:
            append_log(f"- Best unchanged. Current best score={best['score']:.3f}")

        # diagnostics/hypothesis notes
        avg_dd = mean([abs(float(x['metrics'].get('max_drawdown') or 0)) for x in top])
        avg_sh = mean([float(x['metrics'].get('sharpe') or 0) for x in top])
        append_log(f"- Top5 avg DD={avg_dd:.2f}, avg Sharpe={avg_sh:.2f}")
        if avg_dd > 25:
            append_log("- Hypothesis: drawdown too high -> favor higher atr_stop and lower risk next rounds")
        if avg_sh < 0.6:
            append_log("- Hypothesis: weak risk-adjusted return -> tighten regime gate (higher adx_min)")

        history.extend(candidates)

    stamp = datetime.now(timezone.utc).strftime('%Y-%m-%d_%H%MUTC')
    hist_path = os.path.join(REPORTS, f'history_{stamp}.json')
    with open(hist_path, 'w') as f:
        json.dump({'best': best, 'count': len(history), 'history': history}, f, indent=2)

    report = os.path.join(REPORTS, f'report_{stamp}.md')
    with open(report, 'w') as f:
        f.write(f"# 1-Hour Jesse Research Report ({stamp})\n\n")
        f.write(f"- Iterations explored: {iter_no}\n")
        f.write(f"- Candidates evaluated: {len(history)}\n")
        if best:
            m = best['metrics']
            f.write(f"- Best Net Profit: {m['net_profit_percentage']}%\n")
            f.write(f"- Best Win Rate: {m['win_rate']}%\n")
            f.write(f"- Best Max Drawdown: {m['max_drawdown']}%\n")
            f.write(f"- Best Sharpe: {m['sharpe']}\n")
            f.write(f"- Best Trades: {m['total']}\n")
            f.write(f"- Best HP: `{best['hp']}`\n")
        f.write(f"\nRaw history: `{os.path.basename(hist_path)}`\n")

    append_log(f"\n## [{now_utc()}] Loop finished. Report: {os.path.basename(report)}")
    print(report)

if __name__ == '__main__':
    main()
