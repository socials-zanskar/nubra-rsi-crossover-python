"""
RSI Crossover Strategy — End-to-End Example (Nubra Python SDK v3)
==================================================================

A minimal, readable, end-to-end algo trading example built on the
Nubra Python SDK (nubra-sdk). It shows the full loop:

    historical data -> RSI calculation -> crossover signal -> order placement

Strategy logic
--------------
- RSI(14) crossing UP through the oversold level (default 30)  -> BUY signal
- RSI(14) crossing DOWN through the overbought level (default 70) -> SELL signal
  (SELL closes/exits the long position in this example; it does not go short)

This is an EDUCATIONAL / REFERENCE example, not investment advice and not a
production trading bot. Read the "Important Safety Notes" section below
before running it against a real account.

Requirements
------------
    pip install nubra-sdk pandas python-dotenv

Environment
-----------
Copy `.env.example` to `.env` and fill in your credentials. See that file
for the exact keys the SDK expects.

Usage
-----
    # Dry run (default): fetches data, computes RSI, prints signals, places NO orders
    python rsi_crossover_strategy.py --symbol RELIANCE --exchange NSE

    # Live order placement (UAT sandbox by default — see --env)
    python rsi_crossover_strategy.py --symbol RELIANCE --exchange NSE --live

Important Safety Notes
-----------------------
1. This script defaults to `--env UAT` (Nubra's sandbox). You must pass
   `--env PROD` explicitly to touch a live account.
2. Order placement only happens if you pass `--live`. Without it, the
   script only prints what it *would* have done.
3. This example uses a single instrument, single position, market-hours-only
   logic. It has no portfolio management, no multi-leg handling, and no
   proper risk engine. Do not point this at real capital without adding
   your own risk controls (position sizing, max loss, circuit breakers,
   reconciliation, logging, alerting, etc.).
4. RSI crossover on its own is a well-known, well-backtested textbook
   strategy taught for educational purposes. It is not a guaranteed
   profitable strategy. Past performance of any backtest does not
   guarantee future results.
"""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import pandas as pd

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    # python-dotenv is optional; the SDK can also read a real .env itself
    # depending on how env_creds is configured. Falling through is fine.
    pass

from nubra_python_sdk.start_sdk import InitNubraSdk, NubraEnv
from nubra_python_sdk.refdata.instruments import InstrumentData
from nubra_python_sdk.marketdata.market_data import MarketData
from nubra_python_sdk.trading.trading_data import NubraTrader
from nubra_python_sdk.trading.trading_enum import ExchangeEnum


# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------

@dataclass
class StrategyConfig:
    symbol: str
    exchange: str
    lookback_days: int = 120
    interval: str = "1d"
    rsi_period: int = 14
    oversold: float = 30.0
    overbought: float = 70.0
    qty: int = 1
    delivery_type: str = "IDAY"


# --------------------------------------------------------------------------
# RSI
# --------------------------------------------------------------------------

def compute_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """
    Classic Wilder RSI, computed with an exponential (Wilder) moving average.
    Returns a pandas Series aligned with `close`, with the first `period`
    values as NaN (not enough history yet).
    """
    delta = close.diff()

    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)

    avg_gain = gain.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, min_periods=period, adjust=False).mean()

    rs = avg_gain / avg_loss.replace(0, pd.NA)
    rsi = 100 - (100 / (1 + rs))

    # When avg_loss is 0 and avg_gain > 0, RSI is 100 by definition
    rsi = rsi.where(avg_loss != 0, 100.0)
    return rsi


# --------------------------------------------------------------------------
# Data fetching
# --------------------------------------------------------------------------

def fetch_daily_close_series(
    market_data: MarketData, cfg: StrategyConfig
) -> pd.DataFrame:
    """
    Fetches daily OHLC candles for `cfg.symbol` over the last
    `cfg.lookback_days` and returns a DataFrame indexed by timestamp
    with an "open", "high", "low", "close" columns.
    """
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=cfg.lookback_days)

    response = market_data.historical_data(
        {
            "exchange": cfg.exchange,
            "type": "STOCK",
            "values": [cfg.symbol],
            "fields": ["open", "high", "low", "close", "cumulative_volume"],
            "startDate": start_date.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "endDate": end_date.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "interval": cfg.interval,
            "intraDay": False,
            "realTime": False,
        }
    )

    if not response.result or not response.result[0].values:
        raise RuntimeError(
            f"No historical data returned for {cfg.symbol} on {cfg.exchange}. "
            "Check the symbol, exchange, and date range."
        )

    def to_series(points) -> pd.Series:
        return pd.Series(
            data=[p.value for p in points],
            index=pd.to_datetime([p.timestamp for p in points], unit="ns", utc=True),
        )

    stock_chart = None
    for instrument_dict in response.result[0].values:
        if cfg.symbol in instrument_dict:
            stock_chart = instrument_dict[cfg.symbol]
            break

    if stock_chart is None:
        raise RuntimeError(f"Symbol {cfg.symbol} not found in historical response.")

    df = pd.DataFrame(
        {
            "open": to_series(stock_chart.open),
            "high": to_series(stock_chart.high),
            "low": to_series(stock_chart.low),
            "close": to_series(stock_chart.close),
        }
    )
    df.sort_index(inplace=True)
    df.dropna(inplace=True)
    return df


# --------------------------------------------------------------------------
# Signal generation
# --------------------------------------------------------------------------

def latest_crossover_signal(df: pd.DataFrame, cfg: StrategyConfig) -> str:
    """
    Returns "BUY", "SELL", or "HOLD" based on the most recent RSI crossover.

    BUY  -> RSI crossed UP through `oversold` on the latest bar
    SELL -> RSI crossed DOWN through `overbought` on the latest bar
    HOLD -> no crossover on the latest bar
    """
    if len(df) < cfg.rsi_period + 2:
        return "HOLD"

    rsi = compute_rsi(df["close"], cfg.rsi_period)
    df = df.assign(rsi=rsi).dropna(subset=["rsi"])

    if len(df) < 2:
        return "HOLD"

    prev_rsi = df["rsi"].iloc[-2]
    curr_rsi = df["rsi"].iloc[-1]

    crossed_up_from_oversold = prev_rsi <= cfg.oversold < curr_rsi
    crossed_down_from_overbought = prev_rsi >= cfg.overbought > curr_rsi

    if crossed_up_from_oversold:
        return "BUY"
    if crossed_down_from_overbought:
        return "SELL"
    return "HOLD"


# --------------------------------------------------------------------------
# Order placement
# --------------------------------------------------------------------------

def place_market_order(trader: NubraTrader, ref_id: str, qty: int, side: str, delivery_type: str):
    """
    Places a simple market order. MARKET orders on Trading API V3 use
    validityType "IOC" and must not send entryPrice.
    """
    order_payload = {
        "refId": ref_id,
        "qty": qty,
        "side": side,
        "deliveryType": delivery_type,
        "priceType": "MARKET",
        "validityType": "IOC",
        "isMultiLeg": False,
        "executionMode": "ENTRY",
        "stratTags": ["rsi-crossover-example", side.lower()],
    }
    return trader.create_order(order_payload)


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="RSI crossover strategy example on the Nubra Python SDK."
    )
    parser.add_argument("--symbol", default="RELIANCE", help="Trading symbol, e.g. RELIANCE")
    parser.add_argument("--exchange", default="NSE", choices=["NSE", "BSE"], help="Exchange")
    parser.add_argument("--env", default="UAT", choices=["UAT", "PROD"], help="Nubra environment")
    parser.add_argument("--interval", default="1d", help="Candle interval, e.g. 1d, 1h, 15m")
    parser.add_argument("--lookback-days", type=int, default=120, help="History window in days")
    parser.add_argument("--rsi-period", type=int, default=14, help="RSI lookback period")
    parser.add_argument("--oversold", type=float, default=30.0, help="RSI oversold threshold")
    parser.add_argument("--overbought", type=float, default=70.0, help="RSI overbought threshold")
    parser.add_argument("--qty", type=int, default=1, help="Order quantity")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Actually place an order when a signal fires. Without this flag, "
        "the script only prints the signal (dry run).",
    )
    parser.add_argument(
        "--poll-seconds",
        type=int,
        default=0,
        help="If > 0, re-check the signal every N seconds instead of running once.",
    )
    return parser.parse_args()


def run_once(nubra, cfg: StrategyConfig, live: bool) -> None:
    instruments = InstrumentData(nubra)
    market_data = MarketData(nubra)

    df = fetch_daily_close_series(market_data, cfg)
    signal = latest_crossover_signal(df, cfg)

    last_close = df["close"].iloc[-1]
    last_ts = df.index[-1]
    print(f"[{datetime.now().isoformat(timespec='seconds')}] "
          f"{cfg.symbol} last_close={last_close} as_of={last_ts} signal={signal}")

    if signal == "HOLD":
        return

    if not live:
        print(f"  -> DRY RUN: would place a {signal} order for {cfg.qty} qty of {cfg.symbol}. "
              f"Pass --live to actually place it.")
        return

    trader = NubraTrader(nubra)
    exchange_enum = ExchangeEnum.NSE if cfg.exchange == "NSE" else ExchangeEnum.BSE
    instrument = instruments.get_instrument_by_symbol(cfg.symbol, exchange=exchange_enum)

    result = place_market_order(
        trader=trader,
        ref_id=instrument.ref_id,
        qty=cfg.qty,
        side=signal,
        delivery_type=cfg.delivery_type,
    )
    print(f"  -> Order placed. Response: {result}")


def main() -> None:
    args = parse_args()

    cfg = StrategyConfig(
        symbol=args.symbol,
        exchange=args.exchange,
        lookback_days=args.lookback_days,
        interval=args.interval,
        rsi_period=args.rsi_period,
        oversold=args.oversold,
        overbought=args.overbought,
        qty=args.qty,
    )

    if args.live and args.env == "PROD":
        confirm = input(
            f"You are about to run LIVE against PROD for {cfg.symbol}. "
            f"Type 'yes' to continue: "
        )
        if confirm.strip().lower() != "yes":
            print("Aborted.")
            sys.exit(0)

    env = NubraEnv.PROD if args.env == "PROD" else NubraEnv.UAT
    nubra = InitNubraSdk(env, env_creds=True)

    if args.poll_seconds > 0:
        print(f"Polling every {args.poll_seconds}s. Ctrl+C to stop.")
        while True:
            try:
                run_once(nubra, cfg, live=args.live)
            except Exception as exc:  # noqa: BLE001 - example script, keep it simple
                print(f"  -> Error during this cycle: {exc}")
            time.sleep(args.poll_seconds)
    else:
        run_once(nubra, cfg, live=args.live)


if __name__ == "__main__":
    main()
