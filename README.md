# RSI Crossover Strategy — Nubra Python SDK Example

A minimal, end-to-end example of an algorithmic trading strategy built on the
[Nubra Python SDK](https://pypi.org/project/nubra-sdk/) (`nubra-sdk`), Nubra's
broking API for NSE/BSE/MCX.

It walks through the full loop of a real algo strategy in a single readable
Python file:

1. **Authenticate** with the Nubra SDK
2. **Fetch historical daily candles** for a stock
3. **Compute RSI(14)** (Wilder's Relative Strength Index)
4. **Detect a crossover signal**:
   - RSI crossing **up through 30** (oversold) → `BUY`
   - RSI crossing **down through 70** (overbought) → `SELL`
5. **Place an order** through the Nubra Trading API — or just print what it
   would have done, in dry-run mode (the default)

This repo is intentionally small and dependency-light so it's easy to read
top to bottom, fork, and adapt to your own strategy logic.

## Why RSI Crossover?

RSI crossover is one of the most widely taught momentum/mean-reversion
strategies and a common starting point for people learning algo trading. It's
used here purely as a clear, well-understood example of wiring market data →
signal → order execution together — not as a strategy recommendation.

## Requirements

- Python 3.9+
- A Nubra account with API access ([nubra.io](https://nubra.io))
- `nubra-sdk`, `pandas`, `python-dotenv`

Install dependencies:

```bash
pip install -r requirements.txt
```

## Setup

1. Copy `.env.example` to `.env`:

   ```bash
   cp .env.example .env
   ```

2. Fill in your Nubra phone number and MPIN in `.env`. See
   [Nubra's authentication docs](https://nubra.io) for the full list of login
   modes supported by the SDK (OTP, TOTP, institutional).

3. **Never commit your real `.env` file.** It's already excluded via
   `.gitignore`.

## Usage

**Dry run (default, no orders placed):**

```bash
python rsi_crossover_strategy.py --symbol RELIANCE --exchange NSE
```

This fetches recent daily candles, computes RSI, prints the current signal,
and — if a crossover is detected — prints what order *would* have been
placed, without sending anything to the exchange.

**Sandbox trading (UAT):**

```bash
python rsi_crossover_strategy.py --symbol RELIANCE --exchange NSE --live
```

`--env` defaults to `UAT` (Nubra's sandbox environment), so `--live` here
places real orders in the sandbox, not on the live market.

**Live trading (PROD) — use with caution:**

```bash
python rsi_crossover_strategy.py --symbol RELIANCE --exchange NSE --env PROD --live
```

This requires an extra typed confirmation (`yes`) before it will place any
order against a live account.

**Continuous polling instead of a single check:**

```bash
python rsi_crossover_strategy.py --symbol RELIANCE --exchange NSE --poll-seconds 300
```

### All options

| Flag              | Default    | Meaning                                             |
| ----------------- | ---------- | ---------------------------------------------------- |
| `--symbol`        | `RELIANCE` | Trading symbol                                       |
| `--exchange`       | `NSE`      | `NSE` or `BSE`                                       |
| `--env`            | `UAT`      | `UAT` (sandbox) or `PROD` (live)                     |
| `--interval`       | `1d`       | Candle interval (`1d`, `1h`, `15m`, ...)             |
| `--lookback-days`  | `120`      | How much history to pull for the RSI calculation     |
| `--rsi-period`     | `14`       | RSI lookback period                                  |
| `--oversold`       | `30.0`     | RSI oversold threshold (buy trigger)                 |
| `--overbought`     | `70.0`     | RSI overbought threshold (sell trigger)               |
| `--qty`            | `1`        | Order quantity                                       |
| `--live`           | off        | Actually place orders instead of dry-run printing    |
| `--poll-seconds`   | `0`        | If > 0, re-checks the signal on a loop every N seconds |

## How the RSI Is Computed

The script implements Wilder's RSI directly with `pandas`, using an
exponential moving average of gains and losses (`alpha = 1 / period`), rather
than a simple moving average. This matches the classic RSI definition used by
most charting platforms.

## Project Structure

```
.
├── rsi_crossover_strategy.py   # the entire strategy, single file
├── requirements.txt
├── .env.example
├── LICENSE
└── README.md
```

## ⚠️ Important Disclaimers

- **This is an educational example, not investment advice.** RSI crossover
  is a textbook strategy shown here to demonstrate SDK usage end-to-end, not
  a strategy Nubra or Zanskar Securities is recommending you trade with.
- **Not a production trading system.** There is no position sizing beyond a
  fixed quantity, no max-loss/circuit-breaker logic, no reconciliation, no
  persistent state, and no handling of partial fills, network failures, or
  duplicate signals. Add your own risk controls before using real capital.
- **Test in UAT first.** The script defaults to Nubra's sandbox (`UAT`)
  environment and to dry-run mode. Both must be explicitly overridden
  (`--env PROD --live`) to touch a live account.
- **Past performance of any backtest or strategy does not guarantee future
  results.**

## License

MIT — see [LICENSE](LICENSE).
