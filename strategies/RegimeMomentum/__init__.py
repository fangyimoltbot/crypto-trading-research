from jesse.strategies import Strategy
import jesse.indicators as ta
from jesse import utils

class RegimeMomentum(Strategy):
    def hyperparameters(self):
        return [
            {'name': 'fast', 'type': int, 'min': 10, 'max': 70, 'default': 21},
            {'name': 'slow', 'type': int, 'min': 40, 'max': 240, 'default': 89},
            {'name': 'rsi_period', 'type': int, 'min': 7, 'max': 21, 'default': 14},
            {'name': 'rsi_bull', 'type': int, 'min': 45, 'max': 65, 'default': 52},
            {'name': 'rsi_bear', 'type': int, 'min': 35, 'max': 55, 'default': 48},
            {'name': 'adx_period', 'type': int, 'min': 7, 'max': 28, 'default': 14},
            {'name': 'adx_min', 'type': int, 'min': 12, 'max': 35, 'default': 20},
            {'name': 'bb_period', 'type': int, 'min': 10, 'max': 40, 'default': 20},
            {'name': 'bb_dev', 'type': float, 'min': 1.5, 'max': 3.0, 'default': 2.0},
            {'name': 'atr_period', 'type': int, 'min': 7, 'max': 28, 'default': 14},
            {'name': 'atr_stop', 'type': float, 'min': 0.8, 'max': 3.0, 'default': 1.6},
            {'name': 'atr_take', 'type': float, 'min': 1.0, 'max': 5.0, 'default': 2.6},
            {'name': 'risk', 'type': float, 'min': 0.005, 'max': 0.03, 'default': 0.012},
            {'name': 'cooldown', 'type': int, 'min': 0, 'max': 10, 'default': 2},
        ]

    @property
    def fast_ema(self):
        return ta.ema(self.candles, self.hp['fast'])

    @property
    def slow_ema(self):
        return ta.ema(self.candles, self.hp['slow'])

    @property
    def rsi(self):
        return ta.rsi(self.candles, self.hp['rsi_period'])

    @property
    def adx(self):
        return ta.adx(self.candles, self.hp['adx_period'])

    @property
    def bb(self):
        return ta.bollinger_bands(self.candles, self.hp['bb_period'], self.hp['bb_dev'])

    @property
    def atr(self):
        return ta.atr(self.candles, self.hp['atr_period'])

    @property
    def in_trend_regime(self):
        return self.adx > self.hp['adx_min']

    @property
    def in_mean_revert_regime(self):
        return self.adx <= self.hp['adx_min']

    def _cooldown_ok(self):
        if len(self.closed_trades) == 0:
            return True
        last = self.closed_trades[-1]
        return (self.index - last.exit_candle_index) >= self.hp['cooldown']

    def should_long(self):
        if not self._cooldown_ok():
            return False
        trend_entry = self.in_trend_regime and self.fast_ema > self.slow_ema and self.rsi > self.hp['rsi_bull']
        mr_entry = self.in_mean_revert_regime and self.price < self.bb[2] and self.rsi < 30
        return trend_entry or mr_entry

    def should_short(self):
        if not self._cooldown_ok():
            return False
        trend_entry = self.in_trend_regime and self.fast_ema < self.slow_ema and self.rsi < self.hp['rsi_bear']
        mr_entry = self.in_mean_revert_regime and self.price > self.bb[0] and self.rsi > 70
        return trend_entry or mr_entry

    def go_long(self):
        qty = utils.risk_to_qty(self.available_margin, self.hp['risk'], self.price, self.price - self.atr * self.hp['atr_stop'], fee_rate=self.fee_rate)
        qty = max(qty, 0)
        self.buy = qty, self.price
        self.stop_loss = qty, self.price - self.atr * self.hp['atr_stop']
        self.take_profit = qty, self.price + self.atr * self.hp['atr_take']

    def go_short(self):
        qty = utils.risk_to_qty(self.available_margin, self.hp['risk'], self.price, self.price + self.atr * self.hp['atr_stop'], fee_rate=self.fee_rate)
        qty = max(qty, 0)
        self.sell = qty, self.price
        self.stop_loss = qty, self.price + self.atr * self.hp['atr_stop']
        self.take_profit = qty, self.price - self.atr * self.hp['atr_take']

    def should_cancel_entry(self):
        return False
