# Multi-timeframe crypto signal scanner

This standalone Python service scans configured Delta Exchange, BingX, and Binance USD-M Futures perpetual contracts using completed **15-minute, 1-hour, and daily candles**. It sends both the existing RSI/MACD/EMA50 alerts and the MA/ST/VWAP directional strategy alerts.

- Existing long/short setups: RSI > 70 with bullish MACD and close > EMA50, or RSI < 30 with bearish MACD and close < EMA50.
- MA/ST/VWAP strategy: EMA(9/26/50), SuperTrend(10,3) and SuperTrend(20,5), UTC-session VWAP, RSI(14), MACD(12,26,9), and PVT confirmation for symmetric long and short pullbacks. It evaluates completed candles and returns one of `LONG`, `SHORT`, or `FLAT`; at most one directional setup is emitted per symbol and candle.

The strategy sends alert-only trade plans; it does not place or manage orders. Entry alerts calculate a signal-close entry, initial stop, per-unit risk, TP1, a fee buffer, and the post-TP1 stop. The fee buffer is entry × 0.0005 × 2. A signal is suppressed unless `(TP1 reward − fee buffer) / (initial risk + fee buffer) >= 1.2`. Slippage, position sizing, fills, and live exit monitoring are not calculated or managed.

Session VWAP uses HLC3 weighted by candle volume and resets at UTC midnight.

- **Short:** Close below EMA50 and VWAP; slow Supertrend bearish for two closed candles; EMA50/VWAP separation greater than 0.5 × ATR(14); pullback to EMA9 with a close back below it and ST10; EMA9 < EMA26; RSI 35–50 and falling; negative, declining MACD histogram; and PVT < EMA(PVT,10).
- **Long:** The mirrored trend and pullback checks, RSI 50–65 and rising, positive, rising MACD histogram, and PVT > EMA(PVT,10).
- **Risk plan:** Short stop is `max(candle high, ST10) + 0.2 × ATR(14)`; long stop is `min(candle low, ST10) − 0.2 × ATR(14)`. TP1 is 1.5R. After taking 50% at TP1, the suggested stop is entry minus fee buffer minus 0.1 × ATR for shorts, or entry plus fee buffer plus 0.1 × ATR for longs. The remaining position is trailed on ST10 candle closes; the alert also includes its RSI/EMA cross exit condition.

Only new signal alerts are sent, grouped by exchange and timeframe. No-match notices and their diagnostic explanations are not sent. Incomplete exchange scans are retried every 60 seconds until complete, without repeating already completed exchanges. The continuous runner waits for the next candle boundary when it starts, then scans each timeframe at its own interval. GitHub Actions scans 15-minute candles four minutes after each close, hourly candles three minutes after each close, and daily candles at 00:02 UTC (05:32 IST), two minutes after the daily candle closes at 05:30 IST. Scheduled workflow runs can be delayed. The separate [delta-scanner repository](https://github.com/gaubaprakash/delta-scanner) also scans hourly and daily candles. A signal is sent once while the condition remains true for that exchange and symbol; it can alert again if the condition first becomes false and later true again. Alert state is stored separately for each exchange, timeframe, and setup.

The scanner uses the exchanges' public market-data endpoints and does not place trades or require an API key:

- [Delta Exchange API documentation](https://docs.delta.exchange/)
- [BingX API documentation](https://bingx-api.github.io/docs/)
- [Binance USD-M Futures API documentation](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api)

BingX requests use the official endpoint first. If the direct network request fails,
the scanner retries through the configured Jina Reader relay and uses that route for
the rest of that client session. This relay receives only public market-data requests;
set `BINGX_READER_PROXY_URL` to an empty value to disable it, or change it to a
compatible Jina Reader URL when using a different BingX API base URL.

`BINANCE_ENABLED` defaults to `true` for local scans. The GitHub Actions workflow sets
it to `false` because GitHub-hosted runners receive HTTP 451 from Binance USD-M Futures;
those runs scan Delta Exchange and BingX. Set it to `true` only where Binance's official
endpoint is accessible.

## Requirements

- Python 3.10 or newer.
- A Telegram bot token and the destination chat ID.
- Network access to Delta Exchange, BingX, Binance, and Telegram.

No third-party Python packages are needed.

## Telegram setup

1. Create a bot with Telegram's `@BotFather` and copy its token.
2. In Telegram, open the bot and send `/start`.
3. Copy `.env.example` to `.env` in this folder:

   ```powershell
   Copy-Item .env.example .env
   ```

4. Put the new bot token in `.env` as `TELEGRAM_BOT_TOKEN`. Set `TELEGRAM_CHAT_ID` to your destination chat ID. The `.env` file is ignored by Git and should stay private.
5. To look up chat IDs, run this command after setting the bot token in `.env`:

   ```powershell
   python main.py --telegram-chat-id
   ```

   Send `/start` to your bot first if it reports no chats.

Keep the bot token private. If it has been shared, revoke it with `@BotFather`, generate a new token, and update `.env`.

## Choose symbols

The scanner reads symbol lists from the `Symbol_Database` tab in the public Google Sheet:

- https://docs.google.com/spreadsheets/d/17UN3-QGibe42Uin-UuehGyQFj2qw9AiIBxa9dF3oqxE/edit

The Google Sheet is mandatory for symbol selection. Use `NAME=comma,separated,symbols` rows,
or the `Record_ID`, `Exchange`, `Timeframe`, `Symbol`, `Is_Active`, and `Source_Key` table
columns. Lists are refreshed every 30 seconds; a missing list fails closed and scans no
contracts for that exchange/timeframe. Local `.env` symbol lists are not used.

Binance scans USD-M USDT perpetuals. Sheet symbols such as `BTC-USDT` are normalized to
Binance's `BTCUSDT` format. Only active symbols Binance lists as trading USDT perpetuals are
scanned; indices and commodities unsupported by Binance USD-M Futures are skipped.
Binance rows can be controlled independently with `Exchange=BINANCE`, `Timeframe=15M`,
`1H`, or `1D`, and the matching `BINANCE_15M_SYMBOLS`, `BINANCE_1H_SYMBOLS`, or
`BINANCE_1D_SYMBOLS` source key.

To use another sheet, set `GOOGLE_SHEET_CSV_URL` in `.env` to its public CSV export URL.
The scanner logs the symbols checked and warns if a configured symbol is not an active
perpetual contract.

## Run

Run continuous scans on all three timeframes (the default):

```powershell
python main.py
```

## GitHub Actions automation

The `Delta scanner multi-timeframe` workflow scans each timeframe shortly after its candle closes. GitHub Actions scheduled runs can be delayed. Add `TELEGRAM_BOT_TOKEN`
and `TELEGRAM_CHAT_ID` as repository secrets under **Settings → Secrets and variables
→ Actions**. You can also start a scan manually from the repository's **Actions** tab.

Run one scan across all timeframes:

```powershell
python main.py --once
```

Run one scan for a selected timeframe:

```powershell
python main.py --once --timeframe 1h
```

Pass `--timeframe` multiple times to select multiple intervals. Without it, scans use
`15m`, `1h`, and `1d`.

Preview signals without Telegram or changing the saved alert state:

```powershell
python main.py --once --dry-run
```

Run the local tests:

```powershell
python -m unittest -v
```

## Notes

- The scanner covers crypto perpetual futures, not NSE-listed stocks. Product availability comes from both exchanges' APIs.
- The added strategy calculates SuperTrend with ATR periods 10 and 20 and multipliers 3 and 5, plus ATR(14) for the stop buffer. It uses PVT based on close-to-close change and candle volume.
- The scanner requests 121 candles to account for a potentially in-progress candle, then uses up to 120 completed candles per product and timeframe. Products with fewer than 50 completed candles are skipped with a warning.
- Missing/failed candle requests are logged; alert state for those products is retained rather than reset.
- This is a technical-indicator alert, not investment advice or an instruction to trade.
