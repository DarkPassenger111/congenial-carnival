# Macro Regime WarRoom v3.1

**EchoGhost Macro Pressure Engine**

A daily pre-market macro regime classifier that reads 8 live markets simultaneously and tells you in plain English what kind of environment you're trading in — and what to do about it.

No paid data. No subscriptions. Runs in 30 seconds.

---

## What It Does

Every morning you run it. It automatically pulls live data from FRED and Yahoo Finance:

- Treasury yields (2Y, 10Y, yield curve)
- High Yield credit spreads (HY OAS)
- Investment grade credit spreads (BBB OAS)
- Equity volatility (VIX)
- Bond volatility (MOVE)
- US Dollar (DXY)
- Oil (WTI)
- S&P 500 (SPY vs 50/200 DMA)

It reads all of them **together**, not separately, and outputs:

| Output | Description |
|--------|-------------|
| **Regime** | RISK-ON / NEUTRAL / RISK-OFF / PANIC |
| **Personality** | What kind of stress it is (12 named types) |
| **Stress Index** | 0–100 composite score |
| **Action Bias** | One-sentence posture |
| **Fake Panic Filter** | Flags VIX spikes not confirmed by credit |
| **Divergence Detector** | Flags contradictions across asset classes |
| **Regime Shift Alert** | Tells you when the regime just changed |

---

## Regime Personalities

| Personality | What It Means |
|-------------|---------------|
| Goldilocks Drift | Nothing is wrong. Press longs. |
| Inflation Ambush | Oil/rates leading. Favor hard assets. |
| Stagflation Squeeze | Inflation + liquidity stress. Dangerous for duration. |
| Credit Crack | HY/IG spreads widening. Reduce gross. |
| Liquidity Choke | Dollar + vol dominating. Get defensive. |
| Real Panic | Credit AND vol blowing out. Cut beta. |
| System Break Watch | Broad cross-asset breakdown. Treat rallies with suspicion. |
| Equity Tantrum | Stocks down but credit calm. Don't overreact. |
| False Panic | VIX hot but nothing confirmed. Fade it. |
| Crosscurrents | Mixed signals. Pick your spots. |

---

## The Fake Panic Filter

The most valuable single feature.

August 2024: VIX spiked to 38+ on the yen carry unwind. Most people panic-sold. The fake panic filter would have flagged it immediately — HY spreads never moved, BBB never moved, DXY was flat, SPY was above its 200DMA. Classic headline panic, not systemic break.

The filter checks: VIX elevated **AND** credit calm **AND** dollar calm **AND** SPY above 200DMA → flags as fake, suppresses the stress score, outputs "Fade equity panic carefully."

---

## Internal Agents

The engine uses 5 internal agents, each reading a different slice of the market:

| Agent | Reads |
|-------|-------|
| **Hunter** | SPY trend, drawdown |
| **Doctor** | HY/BBB credit spreads |
| **Paranoid** | VIX, MOVE bond vol |
| **Smuggler** | DXY dollar strength |
| **Warlord** | Oil 3d/5d/20d spike, 10Y rates |

Their scores feed the composite stress index alongside the pressure map, shock score, and persistence score.

---

## Install

```bash
pip install -r requirements.txt
```

Or manually:

```bash
pip install pandas numpy requests yfinance
```

---

## Run

```bash
python macro_regime_warroom.py
```

That's it. No API keys. No config. Just run it.

---

## Sample Output

```
════════════════════════════════════════════════════════════════════════════════════
  MACRO REGIME WARROOM v3.1   │   EchoGhost Macro Pressure Engine
════════════════════════════════════════════════════════════════════════════════════
  As of:              2025-03-15
  Regime:             RISK-OFF
  Personality:        System Break Watch
  Stress Index:       42.3 / 100
  Action Bias:        Treat rallies with suspicion. Funding and risk appetite may worsen.
────────────────────────────────────────────────────────────────────────────────────
Market Weather:
  Sky                    Storm
  Threat Type            Mixed
  Stress Persistence     High
  Confirmation           Severe
────────────────────────────────────────────────────────────────────────────────────
Pressure Map:
  Inflation Pressure         16.4
  Credit/Growth Pressure     24.5
  Vol/Liquidity Pressure     22.2
────────────────────────────────────────────────────────────────────────────────────
Internal Agents:
  Hunter                     80.0
  Doctor                     26.7
  Paranoid                   32.3
  Smuggler                    6.5
  Warlord                     4.4
```

---

## How It Handles Data Failures

- **FRED down**: Falls back to `macro_regime_cache.json` (saved on last successful run)
- **Yahoo flaky**: Same cache fallback
- **MOVE ticker missing**: Degrades gracefully, runs without bond vol
- **Stale data**: Warns if last row is more than 3 days old

---

## State Files

The script creates two local files:

- `macro_regime_state.json` — yesterday's regime/personality/stress. Used to detect regime shifts.
- `macro_regime_cache.json` — last known market data. Used as fallback if live fetch fails.

Both are excluded from git via `.gitignore`.

---

## Validation

Logic was stress-tested against reconstructed snapshots of 6 known market stress periods:

| Scenario | Expected | Result |
|----------|----------|--------|
| Mar 2020 – COVID Crash | PANIC / Real Panic | ✓ |
| Jun 2022 – Rate Shock | PANIC / Inflation Ambush | ✓ |
| Aug 2024 – Yen Unwind | RISK-ON / False Panic | ✓ |
| Dec 2018 – Fed Overtightening | RISK-OFF / Credit Crack | ✓ |
| Jan 2024 – Soft Landing | RISK-ON / Goldilocks Drift | ✓ |
| Mar 2025 – Tariff Shock | RISK-OFF / System Break Watch | ✓ |

6/6. Needs formal historical backtest for production use — thresholds are theoretically calibrated, not statistically optimized.

---

## Dependencies

| Package | Use |
|---------|-----|
| pandas | Data wrangling |
| numpy | Z-scores, rolling stats |
| requests | FRED CSV pulls |
| yfinance | VIX, DXY, Oil, SPY |

All free. All standard.

---

## License

MIT
