from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from typing import Sequence


MIN_STRATEGY_CANDLES = 50
FEE_RATE = 0.0005
MIN_NET_REWARD_RISK = 1.2


@dataclass(frozen=True)
class MarketCandle:
    timestamp: int
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass(frozen=True)
class TradePlan:
    side: str
    mode: str
    entry: float
    stop_loss: float
    risk_per_unit: float
    take_profit_1: float
    fee_buffer: float
    breakeven_stop: float
    net_reward_risk: float
    ema9: float
    ema26: float
    ema50: float
    supertrend10: float
    supertrend20: float
    session_vwap: float
    atr14: float
    rsi: float
    macd: float
    macd_signal: float
    pvt: float
    pvt_ema10: float


@dataclass(frozen=True)
class StrategyEvaluation:
    matches: dict[str, TradePlan]
    signal: str = "FLAT"


def _ema(values: Sequence[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(values)
    if not values:
        return result
    current = values[0]
    result[0] = current
    multiplier = 2 / (period + 1)
    for index in range(1, len(values)):
        current += (values[index] - current) * multiplier
        result[index] = current
    return result


def _rsi(closes: Sequence[float], period: int = 14) -> list[float | None]:
    result: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return result

    changes = [current - previous for previous, current in zip(closes, closes[1:])]
    average_gain = sum(max(change, 0.0) for change in changes[:period]) / period
    average_loss = sum(max(-change, 0.0) for change in changes[:period]) / period

    def value(gain: float, loss: float) -> float:
        if gain == 0 and loss == 0:
            return 50.0
        if loss == 0:
            return 100.0
        if gain == 0:
            return 0.0
        relative_strength = gain / loss
        return 100 - 100 / (1 + relative_strength)

    result[period] = value(average_gain, average_loss)
    for index in range(period + 1, len(closes)):
        change = changes[index - 1]
        average_gain = (average_gain * (period - 1) + max(change, 0.0)) / period
        average_loss = (average_loss * (period - 1) + max(-change, 0.0)) / period
        result[index] = value(average_gain, average_loss)
    return result


def _atr(candles: Sequence[MarketCandle], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(candles)
    if len(candles) < period:
        return result

    true_ranges = []
    for index, candle in enumerate(candles):
        if index == 0:
            true_ranges.append(candle.high - candle.low)
            continue
        previous_close = candles[index - 1].close
        true_ranges.append(
            max(
                candle.high - candle.low,
                abs(candle.high - previous_close),
                abs(candle.low - previous_close),
            )
        )

    current = sum(true_ranges[:period]) / period
    result[period - 1] = current
    for index in range(period, len(candles)):
        current = (current * (period - 1) + true_ranges[index]) / period
        result[index] = current
    return result


def _supertrend(
    candles: Sequence[MarketCandle],
    atr_values: Sequence[float | None],
    multiplier: float,
) -> tuple[list[float | None], list[int]]:
    values: list[float | None] = [None] * len(candles)
    directions = [0] * len(candles)
    first_valid = next(
        (index for index, value in enumerate(atr_values) if value is not None),
        len(candles),
    )
    if first_valid == len(candles):
        return values, directions

    upper = [0.0] * len(candles)
    lower = [0.0] * len(candles)
    index = first_valid
    candle = candles[index]
    middle = (candle.high + candle.low) / 2
    atr = atr_values[index]
    if atr is None:
        return values, directions
    upper[index] = middle + multiplier * atr
    lower[index] = middle - multiplier * atr
    directions[index] = 1 if candle.close >= middle else -1
    values[index] = lower[index] if directions[index] == 1 else upper[index]

    for index in range(first_valid + 1, len(candles)):
        candle = candles[index]
        atr = atr_values[index]
        if atr is None:
            continue
        middle = (candle.high + candle.low) / 2
        basic_upper = middle + multiplier * atr
        basic_lower = middle - multiplier * atr
        previous_close = candles[index - 1].close
        upper[index] = (
            basic_upper
            if basic_upper < upper[index - 1]
            or previous_close > upper[index - 1]
            else upper[index - 1]
        )
        lower[index] = (
            basic_lower
            if basic_lower > lower[index - 1]
            or previous_close < lower[index - 1]
            else lower[index - 1]
        )
        previous_direction = directions[index - 1]
        if previous_direction == 1:
            directions[index] = -1 if candle.close < lower[index] else 1
        else:
            directions[index] = 1 if candle.close > upper[index] else -1
        values[index] = lower[index] if directions[index] == 1 else upper[index]
    return values, directions


def _session_vwap(candles: Sequence[MarketCandle]) -> list[float | None]:
    result: list[float | None] = [None] * len(candles)
    current_day = None
    cumulative_volume = 0.0
    cumulative_value = 0.0
    for index, candle in enumerate(candles):
        session_day = datetime.fromtimestamp(
            candle.timestamp,
            timezone.utc,
        ).date()
        if session_day != current_day:
            current_day = session_day
            cumulative_volume = 0.0
            cumulative_value = 0.0
        typical_price = (candle.high + candle.low + candle.close) / 3
        cumulative_volume += candle.volume
        cumulative_value += typical_price * candle.volume
        if cumulative_volume > 0:
            result[index] = cumulative_value / cumulative_volume
    return result


def _pvt(closes: Sequence[float], volumes: Sequence[float]) -> list[float]:
    values = [0.0] * len(closes)
    for index in range(1, len(closes)):
        values[index] = values[index - 1] + volumes[index] * (
            (closes[index] - closes[index - 1]) / closes[index - 1]
        )
    return values


def evaluate_strategy(candles: Sequence[MarketCandle]) -> StrategyEvaluation:
    if len(candles) < MIN_STRATEGY_CANDLES:
        raise ValueError(
            f"At least {MIN_STRATEGY_CANDLES} completed candles are required"
        )
    for candle in candles:
        if (
            not all(
                isfinite(value)
                for value in (
                    candle.open,
                    candle.high,
                    candle.low,
                    candle.close,
                    candle.volume,
                )
            )
            or min(candle.open, candle.high, candle.low, candle.close) <= 0
            or candle.high < max(candle.open, candle.close, candle.low)
            or candle.low > min(candle.open, candle.close, candle.high)
            or candle.volume < 0
        ):
            raise ValueError("Candles must have valid OHLC prices and non-negative volume")

    closes = [candle.close for candle in candles]
    volumes = [candle.volume for candle in candles]
    ema9 = _ema(closes, 9)
    ema26 = _ema(closes, 26)
    ema50 = _ema(closes, 50)
    rsi = _rsi(closes)
    macd_values = [
        (
            fast - slow
            if fast is not None and slow is not None
            else None
        )
        for fast, slow in zip(_ema(closes, 12), _ema(closes, 26))
    ]
    macd_signal: list[float | None] = [None] * len(candles)
    valid_macd = [value for value in macd_values if value is not None]
    signal_values = _ema(valid_macd, 9)
    first_macd_index = next(
        (index for index, value in enumerate(macd_values) if value is not None),
        len(candles),
    )
    for index, value in enumerate(signal_values):
        target_index = first_macd_index + index
        if target_index < len(macd_signal):
            macd_signal[target_index] = value
    macd_histogram = [
        macd - signal if macd is not None and signal is not None else None
        for macd, signal in zip(macd_values, macd_signal)
    ]

    atr10 = _atr(candles, 10)
    atr14 = _atr(candles, 14)
    atr20 = _atr(candles, 20)
    supertrend10, direction10 = _supertrend(candles, atr10, 3.0)
    supertrend20, direction20 = _supertrend(candles, atr20, 5.0)
    vwap = _session_vwap(candles)
    if vwap[-1] is None:
        raise ValueError("Current UTC session has no positive traded volume")
    pvt = _pvt(closes, volumes)
    pvt_ema10 = _ema(pvt, 10)

    last = len(candles) - 1
    if last < 3:
        return StrategyEvaluation({})
    required_current = (
        ema9[last],
        ema26[last],
        ema50[last],
        rsi[last],
        macd_values[last],
        macd_signal[last],
        macd_histogram[last],
        supertrend10[last],
        supertrend20[last],
        atr14[last],
        vwap[last],
        pvt_ema10[last],
        rsi[last - 1],
        macd_histogram[last - 1],
    )
    if any(value is None for value in required_current):
        return StrategyEvaluation({})

    close = closes[last]
    candle = candles[last]
    current_ema9 = ema9[last]
    current_ema26 = ema26[last]
    current_ema50 = ema50[last]
    current_rsi = rsi[last]
    current_macd = macd_values[last]
    current_macd_signal = macd_signal[last]
    current_histogram = macd_histogram[last]
    current_st10 = supertrend10[last]
    current_st20 = supertrend20[last]
    current_atr14 = atr14[last]
    current_vwap = vwap[last]
    current_pvt_ema = pvt_ema10[last]
    previous_rsi = rsi[last - 1]
    previous_histogram = macd_histogram[last - 1]
    if any(
        value is None
        for value in (
            current_ema9,
            current_ema26,
            current_ema50,
            current_rsi,
            current_macd,
            current_macd_signal,
            current_histogram,
            current_st10,
            current_st20,
            current_atr14,
            current_vwap,
            current_pvt_ema,
            previous_rsi,
            previous_histogram,
        )
    ):
        return StrategyEvaluation({})

    current_ema9 = float(current_ema9)
    current_ema26 = float(current_ema26)
    current_ema50 = float(current_ema50)
    current_rsi = float(current_rsi)
    current_macd = float(current_macd)
    current_macd_signal = float(current_macd_signal)
    current_histogram = float(current_histogram)
    current_st10 = float(current_st10)
    current_st20 = float(current_st20)
    current_atr14 = float(current_atr14)
    current_vwap = float(current_vwap)
    current_pvt_ema = float(current_pvt_ema)
    previous_rsi = float(previous_rsi)
    previous_histogram = float(previous_histogram)
    atr_spread = 0.5 * current_atr14
    trend_spread = abs(float(current_ema50) - current_vwap) > atr_spread
    slow_trend_short = direction20[last - 1] == direction20[last] == -1
    slow_trend_long = direction20[last - 1] == direction20[last] == 1

    short_match = (
        close < current_ema50
        and close < current_vwap
        and trend_spread
        and slow_trend_short
        and candle.high >= current_ema9
        and close < current_ema9
        and close < current_st10
        and current_ema9 < current_ema26
        and 35 <= current_rsi <= 50
        and current_rsi < previous_rsi
        and current_histogram < 0
        and current_histogram < previous_histogram
        and pvt[last] < current_pvt_ema
    )
    long_match = (
        close > current_ema50
        and close > current_vwap
        and trend_spread
        and slow_trend_long
        and candle.low <= current_ema9
        and close > current_ema9
        and close > current_st10
        and current_ema9 > current_ema26
        and 50 <= current_rsi <= 65
        and current_rsi > previous_rsi
        and current_histogram > 0
        and current_histogram > previous_histogram
        and pvt[last] > current_pvt_ema
    )

    if short_match == long_match:
        return StrategyEvaluation({})

    side = "SHORT" if short_match else "LONG"
    setup = (
        "ma_st_vwap_pullback_short"
        if short_match
        else "ma_st_vwap_pullback_long"
    )
    stop_loss = (
        max(candle.high, current_st10) + 0.2 * current_atr14
        if short_match
        else min(candle.low, current_st10) - 0.2 * current_atr14
    )
    risk = stop_loss - close if short_match else close - stop_loss
    if risk <= 0:
        return StrategyEvaluation({})

    take_profit_1 = close - 1.5 * risk if short_match else close + 1.5 * risk
    fee_buffer = close * FEE_RATE * 2
    net_reward = 1.5 * risk - fee_buffer
    net_risk = risk + fee_buffer
    net_reward_risk = net_reward / net_risk
    if net_reward <= 0 or net_reward_risk < MIN_NET_REWARD_RISK:
        return StrategyEvaluation({})

    breakeven_stop = (
        close - fee_buffer - 0.1 * current_atr14
        if short_match
        else close + fee_buffer + 0.1 * current_atr14
    )
    plan = TradePlan(
        side=side,
        mode="pullback",
        entry=close,
        stop_loss=stop_loss,
        risk_per_unit=risk,
        take_profit_1=take_profit_1,
        fee_buffer=fee_buffer,
        breakeven_stop=breakeven_stop,
        net_reward_risk=net_reward_risk,
        ema9=current_ema9,
        ema26=current_ema26,
        ema50=float(current_ema50),
        supertrend10=current_st10,
        supertrend20=float(current_st20),
        session_vwap=current_vwap,
        atr14=current_atr14,
        rsi=current_rsi,
        macd=current_macd,
        macd_signal=current_macd_signal,
        pvt=pvt[last],
        pvt_ema10=current_pvt_ema,
    )
    return StrategyEvaluation({setup: plan}, side)
