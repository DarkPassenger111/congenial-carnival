#!/usr/bin/env python3
"""
MACRO REGIME WARROOM v3.1
─────────────────────────
EchoGhost-style macro regime engine.

Pressure Map:
    Inflation Pressure
    Credit/Growth Pressure
    Vol/Liquidity Pressure

Internal agents:
    Hunter   = trend / price damage
    Doctor   = credit health
    Paranoid = vol + plumbing
    Smuggler = dollar + liquidity
    Warlord  = oil / inflation shock

Features:
    Confirmation engine
    Shock vs Persistence separation
    Divergence detector
    Fake panic filter
    Market weather report
    Named regime personalities
    Action bias suggestions
    Regime shift detection
    FRED failure recovery (falls back to local cache)
    MOVE fallback chain (^MOVE → MOVE)
    Warlord 3d spike sensitivity
    Stale data warning

Dependencies:
    pip install pandas numpy requests yfinance
"""

from __future__ import annotations

import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests
import yfinance as yf


# ────────────────────────────────────────────────
# CONFIG
# ────────────────────────────────────────────────

LOOKBACK_DAYS = 600
ZSCORE_WINDOW = 252
STATE_FILE    = Path("macro_regime_state.json")
CACHE_FILE    = Path("macro_regime_cache.json")


# ────────────────────────────────────────────────
# DATA FETCH
# ────────────────────────────────────────────────

def fetch_fred_series(series_id: str, days: int = LOOKBACK_DAYS) -> pd.Series:
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    try:
        r = requests.get(url, timeout=20)
        r.raise_for_status()
        df = pd.read_csv(io.StringIO(r.text))
        df["DATE"]    = pd.to_datetime(df["DATE"], errors="coerce")
        df[series_id] = pd.to_numeric(df[series_id], errors="coerce")
        s = df.set_index("DATE")[series_id].dropna().sort_index()
        s.name = series_id
        return s.tail(days)
    except Exception as e:
        print(f"  [WARN] FRED {series_id} failed: {e}")
        return pd.Series(dtype=float, name=series_id)


def fetch_yahoo_series(
    symbols: list[str], days: int = LOOKBACK_DAYS
) -> tuple[pd.Series | None, str | None]:
    start = (
        datetime.now(timezone.utc) - timedelta(days=int(days * 2.6))
    ).date().isoformat()

    for sym in symbols:
        try:
            df = yf.download(sym, start=start, progress=False, threads=False, auto_adjust=False)
            if df is None or df.empty:
                continue
            close = df.get("Close")
            if close is None:
                continue
            if isinstance(close, pd.DataFrame):
                close = close.iloc[:, 0]
            close = pd.to_numeric(close, errors="coerce").dropna().tail(days)
            if len(close) < 30:
                continue
            close.name = sym
            return close, sym
        except Exception:
            continue

    return None, None


def save_cache(df: pd.DataFrame) -> None:
    try:
        cache = {
            col: {str(k): v for k, v in df[col].dropna().tail(10).items()}
            for col in df.columns
        }
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(cache, f)
    except Exception:
        pass


def load_cache() -> pd.DataFrame | None:
    if not CACHE_FILE.exists():
        return None
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
        series = {
            col: pd.Series(
                {pd.Timestamp(k): float(v) for k, v in vals.items()}, name=col
            )
            for col, vals in raw.items()
        }
        df = pd.concat(series, axis=1).sort_index()
        print("  [INFO] Loaded from local cache (live fetch failed).")
        return df
    except Exception:
        return None


def load_dataset() -> pd.DataFrame:
    series: dict[str, pd.Series] = {}

    # FRED
    series["DGS10"]   = fetch_fred_series("DGS10")
    series["DGS2"]    = fetch_fred_series("DGS2")
    series["HY_OAS"]  = fetch_fred_series("BAMLH0A0HYM2")
    series["BBB_OAS"] = fetch_fred_series("BAMLC0A4CBBB")

    fred_ok = all(len(series[k]) > 10 for k in ["DGS10", "DGS2", "HY_OAS", "BBB_OAS"])
    if not fred_ok:
        print("  [WARN] FRED incomplete — attempting cache fallback.")
        cached = load_cache()
        if cached is not None:
            for k in ["DGS10", "DGS2", "HY_OAS", "BBB_OAS"]:
                if k in cached.columns and len(series[k]) < 10:
                    series[k] = cached[k].dropna()
                    print(f"  [INFO] Using cached {k}")

    # Yahoo
    vix,  vix_sym  = fetch_yahoo_series(["^VIX"])
    move, move_sym = fetch_yahoo_series(["^MOVE", "MOVE"])
    dxy,  dxy_sym  = fetch_yahoo_series(["DX-Y.NYB", "UUP"])
    oil,  oil_sym  = fetch_yahoo_series(["CL=F"])
    spy,  spy_sym  = fetch_yahoo_series(["SPY"])

    # Cache fallback for Yahoo if needed
    yahoo_map = {"VIX": vix, "DXY": dxy, "OIL": oil, "SPY": spy}
    missing = [k for k, v in yahoo_map.items() if v is None]
    if missing:
        cached = load_cache()
        if cached is not None:
            recovered = []
            if vix is None and "VIX" in cached.columns:
                vix = cached["VIX"].dropna(); vix_sym = "cached"; recovered.append("VIX")
            if dxy is None and "DXY" in cached.columns:
                dxy = cached["DXY"].dropna(); dxy_sym = "cached"; recovered.append("DXY")
            if oil is None and "OIL" in cached.columns:
                oil = cached["OIL"].dropna(); oil_sym = "cached"; recovered.append("OIL")
            if spy is None and "SPY" in cached.columns:
                spy = cached["SPY"].dropna(); spy_sym = "cached"; recovered.append("SPY")
            if recovered:
                print(f"  [INFO] Recovered from cache: {', '.join(recovered)}")
        missing = [k for k, v in {"VIX": vix, "DXY": dxy, "OIL": oil, "SPY": spy}.items() if v is None]
        if missing:
            raise RuntimeError(f"Missing critical series, no cache fallback: {', '.join(missing)}")

    series["VIX"] = vix
    series["DXY"] = dxy
    series["OIL"] = oil
    series["SPY"] = spy
    if move is not None:
        series["MOVE"] = move

    df = pd.concat(series, axis=1).sort_index().ffill().tail(LOOKBACK_DAYS)

    # Stale data warning
    last_date = df.index[-1].date()
    today     = datetime.now(timezone.utc).date()
    lag       = (today - last_date).days
    if lag > 3:
        print(f"  [WARN] Last data row is {lag} days old ({last_date}). FRED may be lagging.")

    print(
        f"  Data loaded | VIX={vix_sym}, MOVE={move_sym or 'N/A'}, "
        f"DXY={dxy_sym}, OIL={oil_sym}, SPY={spy_sym}"
    )

    save_cache(df)
    return df


# ────────────────────────────────────────────────
# FEATURES
# ────────────────────────────────────────────────

def zscore(series: pd.Series, window: int = ZSCORE_WINDOW, min_periods: int = 60) -> pd.Series:
    mean = series.rolling(window, min_periods=min_periods).mean()
    std  = series.rolling(window, min_periods=min_periods).std()
    return (series - mean) / std.clip(lower=1e-6)


def clamp(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return float(max(lo, min(hi, x)))


def scale_linear(value: float, low: float, high: float) -> float:
    if pd.isna(value):
        return 0.0
    if high == low:
        return 0.0
    return clamp((value - low) / (high - low) * 100.0)


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    df["2s10s"] = df["DGS10"] - df["DGS2"]

    # Oil — 3d added for Warlord fresh-spike sensitivity
    df["OIL_3d_pct"]  = df["OIL"].pct_change(3)  * 100
    df["OIL_5d_pct"]  = df["OIL"].pct_change(5)  * 100
    df["OIL_20d_pct"] = df["OIL"].pct_change(20) * 100

    df["DXY_5d_pct"]  = df["DXY"].pct_change(5)  * 100
    df["DXY_20d_pct"] = df["DXY"].pct_change(20) * 100

    df["HY_5d_bps"]   = df["HY_OAS"].diff(5)  * 100
    df["HY_20d_bps"]  = df["HY_OAS"].diff(20) * 100

    df["BBB_5d_bps"]  = df["BBB_OAS"].diff(5)  * 100
    df["BBB_20d_bps"] = df["BBB_OAS"].diff(20) * 100

    df["VIX_5d_pct"]   = df["VIX"].pct_change(5) * 100
    df["VIX_20d_mean"] = df["VIX"].rolling(20).mean()

    if "MOVE" in df.columns:
        df["MOVE_5d_pct"]   = df["MOVE"].pct_change(5) * 100
        df["MOVE_20d_mean"] = df["MOVE"].rolling(20).mean()

    df["SPY_20"]  = df["SPY"].rolling(20).mean()
    df["SPY_50"]  = df["SPY"].rolling(50).mean()
    df["SPY_200"] = df["SPY"].rolling(200).mean()

    df["SPY_50d_high"]         = df["SPY"].rolling(50).max()
    df["SPY_drawdown_50d_pct"] = (df["SPY"] / df["SPY_50d_high"] - 1.0) * 100

    z_cols = ["HY_OAS", "BBB_OAS", "VIX", "DXY", "DGS10"]
    if "MOVE" in df.columns:
        z_cols.append("MOVE")
    for col in z_cols:
        df[f"{col}_z"] = zscore(df[col])

    df["curve_20d_change"] = df["2s10s"].diff(20)
    df["curve_5d_change"]  = df["2s10s"].diff(5)

    df["HY_persist_20"]           = (df["HY_5d_bps"]  > 10).rolling(20).mean() * 100
    df["BBB_persist_20"]          = (df["BBB_5d_bps"] >  5).rolling(20).mean() * 100
    df["VIX_persist_20"]          = (df["VIX"]        > 20).rolling(20).mean() * 100
    df["DXY_persist_20"]          = (df["DXY_5d_pct"] >  1).rolling(20).mean() * 100
    df["OIL_persist_20"]          = (df["OIL_5d_pct"] >  3).rolling(20).mean() * 100
    df["SPY_below_50_persist_20"] = (df["SPY"] < df["SPY_50"]).rolling(20).mean() * 100

    return df


# ────────────────────────────────────────────────
# PRESSURE MAP
# ────────────────────────────────────────────────

def compute_pressure_map(row: pd.Series) -> dict[str, float]:
    inflation = 0.0
    credit    = 0.0
    liquidity = 0.0

    inflation += scale_linear(row.get("OIL_20d_pct",  np.nan), 5,   20)  * 0.45
    inflation += scale_linear(row.get("DGS10_z",       np.nan), 0.3,  2.0) * 0.25
    inflation += scale_linear(row.get("DXY_20d_pct",  np.nan), 2,    6)   * 0.15

    curve         = row.get("2s10s",            np.nan)
    curve_20d_chg = row.get("curve_20d_change",  np.nan)
    if pd.notna(curve) and pd.notna(curve_20d_chg):
        if curve_20d_chg > 0 and curve > -0.20:
            inflation += 12

    credit += scale_linear(row.get("HY_OAS_z",              np.nan), 0.5,  2.5) * 0.45
    credit += scale_linear(row.get("HY_20d_bps",            np.nan), 15,  100)  * 0.25
    credit += scale_linear(row.get("BBB_OAS_z",             np.nan), 0.5,  2.0) * 0.15
    credit += scale_linear(-row.get("SPY_drawdown_50d_pct", 0.0),    3,   12)   * 0.15

    liquidity += scale_linear(row.get("VIX_z",               np.nan), 0.5,  2.5) * 0.35
    if pd.notna(row.get("MOVE_z", np.nan)):
        liquidity += scale_linear(row.get("MOVE_z", np.nan), 0.5, 2.5) * 0.25
    liquidity += scale_linear(row.get("DXY_20d_pct",          np.nan), 2,    6)   * 0.25
    liquidity += scale_linear(-row.get("SPY_drawdown_50d_pct", 0.0),   3,   12)   * 0.15

    return {
        "Inflation Pressure":     round(clamp(inflation), 1),
        "Credit/Growth Pressure": round(clamp(credit),    1),
        "Vol/Liquidity Pressure": round(clamp(liquidity), 1),
    }


# ────────────────────────────────────────────────
# INTERNAL AGENTS
# ────────────────────────────────────────────────

def compute_agents(row: pd.Series) -> dict[str, float]:
    hunter   = 0.0
    doctor   = 0.0
    paranoid = 0.0
    smuggler = 0.0
    warlord  = 0.0

    if pd.notna(row.get("SPY_50"))  and row["SPY"] < row["SPY_50"]:  hunter += 25
    if pd.notna(row.get("SPY_200")) and row["SPY"] < row["SPY_200"]: hunter += 35
    hunter += scale_linear(-row.get("SPY_drawdown_50d_pct", 0.0), 2, 12) * 0.4

    doctor += scale_linear(row.get("HY_OAS_z",  np.nan), 0.3, 2.5) * 0.45
    doctor += scale_linear(row.get("HY_20d_bps", np.nan), 15, 100)  * 0.30
    doctor += scale_linear(row.get("BBB_OAS_z", np.nan), 0.3, 2.0) * 0.25

    paranoid += scale_linear(row.get("VIX_z",  np.nan), 0.3, 2.5) * 0.55
    if pd.notna(row.get("MOVE_z", np.nan)):
        paranoid += scale_linear(row.get("MOVE_z", np.nan), 0.3, 2.5) * 0.45

    smuggler += scale_linear(row.get("DXY_20d_pct", np.nan), 1.5, 6)   * 0.65
    smuggler += scale_linear(row.get("DXY_z",        np.nan), 0.4, 2.0) * 0.35

    # Warlord: 3d spike added alongside 5d/20d for faster fresh-move detection
    warlord += scale_linear(row.get("OIL_20d_pct", np.nan), 5,   22)  * 0.45
    warlord += scale_linear(row.get("OIL_5d_pct",  np.nan), 2,   10)  * 0.25
    warlord += scale_linear(row.get("OIL_3d_pct",  np.nan), 1.5,  7)  * 0.10
    warlord += scale_linear(row.get("DGS10_z",      np.nan), 0.3,  2.0) * 0.20

    return {
        "Hunter":   round(clamp(hunter),   1),
        "Doctor":   round(clamp(doctor),   1),
        "Paranoid": round(clamp(paranoid), 1),
        "Smuggler": round(clamp(smuggler), 1),
        "Warlord":  round(clamp(warlord),  1),
    }


# ────────────────────────────────────────────────
# SHOCK / PERSISTENCE / CONFIRMATION
# ────────────────────────────────────────────────

def compute_shock_score(row: pd.Series) -> float:
    score = 0.0
    score += scale_linear(row.get("HY_5d_bps",       np.nan), 10, 50)    * 0.25
    score += scale_linear(row.get("BBB_5d_bps",      np.nan),  5, 20)    * 0.10
    score += scale_linear(row.get("OIL_5d_pct",      np.nan),  2, 10)    * 0.20
    score += scale_linear(row.get("VIX_5d_pct",      np.nan),  5, 40)    * 0.20
    score += scale_linear(row.get("DXY_5d_pct",      np.nan),  1,  4)    * 0.10
    score += scale_linear(row.get("curve_5d_change",  np.nan), 0.05, 0.35) * 0.15
    return round(clamp(score), 1)


def compute_persistence_score(row: pd.Series) -> float:
    components = [
        row.get("HY_persist_20"),
        row.get("BBB_persist_20"),
        row.get("VIX_persist_20"),
        row.get("DXY_persist_20"),
        row.get("OIL_persist_20"),
        row.get("SPY_below_50_persist_20"),
    ]
    vals = [x for x in components if pd.notna(x)]
    return round(float(np.mean(vals)), 1) if vals else 0.0


def compute_confirmation(row: pd.Series) -> tuple[int, str, list[str]]:
    hits: list[str] = []

    if row.get("HY_20d_bps",  0) > 25 or row.get("HY_OAS_z",  -99) > 0.8: hits.append("credit")
    if row.get("BBB_20d_bps", 0) > 10 or row.get("BBB_OAS_z", -99) > 0.9: hits.append("ig")
    if row.get("VIX",         0) > 22 or row.get("VIX_z",     -99) > 1.0:  hits.append("equity_vol")
    if pd.notna(row.get("MOVE_z", np.nan)) and row.get("MOVE_z", -99) > 1.0: hits.append("bond_vol")
    if row.get("DXY_20d_pct", 0) > 3:  hits.append("dollar")
    if row.get("OIL_20d_pct", 0) > 10: hits.append("oil")
    if pd.notna(row.get("SPY_50")) and row["SPY"] < row["SPY_50"]: hits.append("trend")

    count = len(hits)
    label = "Weak" if count <= 1 else "Moderate" if count == 2 else "Strong" if count == 3 else "Severe"
    return count, label, hits


# ────────────────────────────────────────────────
# DIVERGENCES / FAKE PANIC / PERSONALITY
# ────────────────────────────────────────────────

def detect_divergences(row: pd.Series, pressures: dict[str, float]) -> list[str]:
    out: list[str] = []

    spy_above_50  = pd.notna(row.get("SPY_50"))  and row["SPY"] > row["SPY_50"]
    spy_above_200 = pd.notna(row.get("SPY_200")) and row["SPY"] > row["SPY_200"]

    if row.get("HY_20d_bps", 0) > 25 and spy_above_50:
        out.append("Stocks holding up while credit worsens")
    if row.get("VIX", 0) > 24 and row.get("HY_20d_bps", 0) < 10 and row.get("BBB_20d_bps", 0) < 5:
        out.append("VIX elevated but credit not confirming")
    if row.get("OIL_20d_pct", 0) > 12 and row.get("DGS10_z", 0) > 0.8 and spy_above_200:
        out.append("Inflation pressure building under a still-stable equity surface")
    if (
        pd.notna(row.get("SPY_50"))
        and row["SPY"] < row["SPY_50"]
        and row.get("HY_20d_bps",  0) < 10
        and row.get("BBB_20d_bps", 0) < 5
    ):
        out.append("Equity tantrum without broad credit confirmation")

    if pressures["Inflation Pressure"]     > 60 and pressures["Credit/Growth Pressure"] < 35:
        out.append("Inflation risk dominant, credit still calm")
    if pressures["Credit/Growth Pressure"] > 60 and pressures["Vol/Liquidity Pressure"] < 40:
        out.append("Credit cracking before full vol/liquidity panic")

    return out


def fake_panic_filter(row: pd.Series) -> tuple[bool, str]:
    vix_hot        = row.get("VIX", 0) > 24 or row.get("VIX_z", -99) > 1.2
    hy_calm        = row.get("HY_20d_bps",  0) < 15 and row.get("HY_OAS_z",  0) < 0.8
    bbb_calm       = row.get("BBB_20d_bps", 0) <  8 and row.get("BBB_OAS_z", 0) < 0.8
    dollar_calm    = row.get("DXY_20d_pct", 0) < 2.5
    spy_not_broken = pd.notna(row.get("SPY_200")) and row["SPY"] > row["SPY_200"]

    if vix_hot and hy_calm and bbb_calm and dollar_calm and spy_not_broken:
        return True, "Likely headline panic, not systemic break"
    return False, ""


def determine_personality(
    pressures: dict[str, float],
    confirmation_count: int,
    fake_panic: bool,
    row: pd.Series,
) -> str:
    infl         = pressures["Inflation Pressure"]
    cred         = pressures["Credit/Growth Pressure"]
    liq          = pressures["Vol/Liquidity Pressure"]
    max_pressure = max(infl, cred, liq)

    if fake_panic:
        return "False Panic"

    # System Break Watch fires before Goldilocks — catches moderate cross-asset
    # breaks (tariff shock etc.) where no single pressure dimension blows out.
    # Gate: max_pressure < 60 prevents overriding cleaner high-pressure labels.
    if (
        confirmation_count >= 4
        and pd.notna(row.get("SPY_50"))
        and row["SPY"] < row["SPY_50"]
        and max_pressure < 60
    ):
        return "System Break Watch"

    if infl < 25 and cred < 25 and liq < 25:
        return "Goldilocks Drift"

    # Inflation Ambush: inflation is the MAX pressure — handles 2022 where
    # credit was also elevated but inflation clearly owned the narrative.
    if infl > 60 and infl == max_pressure:
        return "Inflation Ambush"

    if infl > 50 and liq > 50 and cred < 45:
        return "Stagflation Squeeze"

    if cred > 60 and liq < 50:
        return "Credit Crack"

    if liq > 60 and cred < 50:
        return "Liquidity Choke"

    if cred > 55 and liq > 55 and confirmation_count >= 3:
        return "Real Panic"

    if confirmation_count >= 4 and max_pressure > 55:
        return "System Break Watch"

    if (
        pd.notna(row.get("SPY_50"))
        and row["SPY"] < row["SPY_50"]
        and cred < 35
        and liq  < 35
    ):
        return "Equity Tantrum"

    return "Crosscurrents"


# ────────────────────────────────────────────────
# ACTION BIAS / WEATHER
# ────────────────────────────────────────────────

def action_bias(
    regime: str,
    personality: str,
    pressures: dict[str, float],
    fake_panic: bool,
) -> str:
    if fake_panic:
        return "Fade equity panic carefully. Do not assume systemic break."

    bias_map = {
        "Goldilocks Drift":    "Press longs selectively. Risk backdrop still friendly.",
        "Inflation Ambush":    "Favor energy, hard assets, value. Be careful with duration and junk beta.",
        "Credit Crack":        "Reduce gross. Avoid junk beta. Prepare for deeper equity damage.",
        "Liquidity Choke":     "Stay defensive. Dollar and vol are becoming the problem.",
        "Stagflation Squeeze": "Dangerous for duration and cyclicals. Hard assets and defense matter.",
        "Real Panic":          "Protect capital first. Cut beta. Do not short the hole blindly.",
        "System Break Watch":  "Treat rallies with suspicion. Funding and risk appetite may worsen.",
        "Equity Tantrum":      "Respect the drawdown, but watch credit for confirmation before overreacting.",
    }
    if personality in bias_map:
        return bias_map[personality]

    return {
        "RISK-ON":  "Risk backdrop healthy. Stay constructive.",
        "NEUTRAL":  "Keep size sane. Pick spots.",
        "RISK-OFF": "Trim risk and tighten up.",
    }.get(regime, "Defense first. Capital preservation mode.")


def market_weather(
    stress_index: float,
    personality: str,
    confirmation_label: str,
    persistence: float,
) -> dict[str, str]:
    if stress_index < 18:   sky = "Clear"
    elif stress_index < 35: sky = "Cloudy"
    elif stress_index < 60: sky = "Storm"
    else:                   sky = "Black Ice"

    if "Inflation" in personality or "Stagflation" in personality:
        threat = "Inflation"
    elif "Credit" in personality:
        threat = "Credit"
    elif personality in ("Liquidity Choke", "Real Panic", "System Break Watch"):
        threat = "Liquidity"
    else:
        threat = "Mixed"

    persist_label = "Low" if persistence < 20 else ("Moderate" if persistence < 45 else "High")

    return {
        "Sky":                sky,
        "Threat Type":        threat,
        "Stress Persistence": persist_label,
        "Confirmation":       confirmation_label,
    }


# ────────────────────────────────────────────────
# CORE ENGINE
# ────────────────────────────────────────────────

def compute_regime(df: pd.DataFrame) -> dict[str, Any]:
    row = df.iloc[-1]

    pressures                                                    = compute_pressure_map(row)
    agents                                                       = compute_agents(row)
    shock                                                        = compute_shock_score(row)
    persistence                                                  = compute_persistence_score(row)
    confirmation_count, confirmation_label, confirmation_hits    = compute_confirmation(row)
    divergences                                                  = detect_divergences(row, pressures)
    fake_panic, fake_panic_msg                                   = fake_panic_filter(row)

    base = (
        np.mean(list(pressures.values())) * 0.45
        + np.mean(list(agents.values()))  * 0.25
        + shock                           * 0.15
        + persistence                     * 0.15
    )

    if confirmation_count == 2:   base += 4
    elif confirmation_count == 3: base += 8
    elif confirmation_count >= 4: base += 14

    if fake_panic:
        base -= 12

    stress_index = round(clamp(base), 1)

    if stress_index <= 18:   regime = "RISK-ON"
    elif stress_index <= 38: regime = "NEUTRAL"
    elif stress_index <= 65: regime = "RISK-OFF"
    else:                    regime = "PANIC"

    personality = determine_personality(
        pressures=pressures,
        confirmation_count=confirmation_count,
        fake_panic=fake_panic,
        row=row,
    )

    bias    = action_bias(regime, personality, pressures, fake_panic)
    weather = market_weather(stress_index, personality, confirmation_label, persistence)

    notes: list[str] = []
    if fake_panic and fake_panic_msg:
        notes.append(fake_panic_msg)
    if confirmation_hits:
        notes.append(f"Cross-asset confirmation: {', '.join(confirmation_hits)}")
    if shock > 60:
        notes.append("Shock score hot: something changed fast.")
    if persistence > 50:
        notes.append("Persistence elevated: stress is sticking around.")
    if pressures["Inflation Pressure"] > 60:
        notes.append("Inflation pressure dominant.")
    if pressures["Credit/Growth Pressure"] > 60:
        notes.append("Credit deterioration is becoming the main threat.")
    if pressures["Vol/Liquidity Pressure"] > 60:
        notes.append("Vol/liquidity stress is doing real damage.")
    notes.extend(divergences)

    return {
        "asof":               df.index[-1].strftime("%Y-%m-%d"),
        "row":                row,
        "regime":             regime,
        "personality":        personality,
        "stress_index":       stress_index,
        "pressures":          pressures,
        "agents":             agents,
        "shock":              shock,
        "persistence":        persistence,
        "confirmation_count": confirmation_count,
        "confirmation_label": confirmation_label,
        "confirmation_hits":  confirmation_hits,
        "divergences":        divergences,
        "fake_panic":         fake_panic,
        "action_bias":        bias,
        "weather":            weather,
        "notes":              notes,
    }


# ────────────────────────────────────────────────
# STATE
# ────────────────────────────────────────────────

def load_previous_state() -> dict[str, Any]:
    if STATE_FILE.exists():
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_state(summary: dict[str, Any]) -> None:
    state = {
        "asof":         summary["asof"],
        "regime":       summary["regime"],
        "personality":  summary["personality"],
        "stress_index": summary["stress_index"],
        "action_bias":  summary["action_bias"],
    }
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


# ────────────────────────────────────────────────
# REPORT
# ────────────────────────────────────────────────

def print_report(summary: dict[str, Any]) -> None:
    row  = summary["row"]
    prev = load_previous_state()

    prev_regime      = prev.get("regime")
    prev_personality = prev.get("personality")
    prev_stress      = prev.get("stress_index")

    regime_changed      = prev_regime      is not None and prev_regime      != summary["regime"]
    personality_changed = prev_personality is not None and prev_personality != summary["personality"]
    stress_jump         = prev_stress      is not None and abs(summary["stress_index"] - float(prev_stress)) >= 10

    print("\n" + "═" * 84)
    print("  MACRO REGIME WARROOM v3.1   │   EchoGhost Macro Pressure Engine")
    print("═" * 84)
    print(f"  As of:              {summary['asof']}")
    print(f"  Regime:             {summary['regime']}")
    print(f"  Personality:        {summary['personality']}")
    print(f"  Stress Index:       {summary['stress_index']:.1f} / 100")
    print(f"  Action Bias:        {summary['action_bias']}")

    if regime_changed:
        print(f"  *** REGIME SHIFT    → {summary['regime']} from {prev_regime} ***")
    if personality_changed:
        print(f"  *** PERSONALITY SHIFT → {summary['personality']} from {prev_personality} ***")
    if stress_jump:
        print(f"  *** STRESS JUMP     → {prev_stress:.1f} → {summary['stress_index']:.1f} ***")

    print("─" * 84)
    print("Market Weather:")
    for k, v in summary["weather"].items():
        print(f"  {k:<22} {v}")

    print("─" * 84)
    print("Pressure Map:")
    for k, v in summary["pressures"].items():
        print(f"  {k:<26} {v:5.1f}")

    print("─" * 84)
    print("Internal Agents:")
    for k, v in summary["agents"].items():
        print(f"  {k:<26} {v:5.1f}")

    print("─" * 84)
    print("Shock / Persistence / Confirmation:")
    print(f"  Shock Score               {summary['shock']:5.1f}")
    print(f"  Persistence Score         {summary['persistence']:5.1f}")
    print(f"  Confirmation Count        {summary['confirmation_count']:5d}")
    print(f"  Confirmation Strength     {summary['confirmation_label']}")
    print(f"  Confirmation Hits         {', '.join(summary['confirmation_hits']) if summary['confirmation_hits'] else 'none'}")

    print("─" * 84)
    print("Key Levels:")
    print(f"  10Y / 2Y / curve       {row['DGS10']:5.2f} / {row['DGS2']:5.2f} / {row['2s10s']:6.2f}")
    print(f"  HY OAS                 {row['HY_OAS']:5.2f}%   (20d Δ: {row.get('HY_20d_bps', np.nan):6.1f} bps)")
    print(f"  BBB OAS                {row['BBB_OAS']:5.2f}%   (20d Δ: {row.get('BBB_20d_bps', np.nan):6.1f} bps)")
    print(f"  VIX                    {row['VIX']:5.2f}   (z: {row.get('VIX_z', np.nan):5.2f})")
    if "MOVE" in row.index and pd.notna(row["MOVE"]):
        print(f"  MOVE                   {row['MOVE']:5.2f}   (z: {row.get('MOVE_z', np.nan):5.2f})")
    print(f"  DXY                    {row['DXY']:5.2f}   (20d Δ: {row.get('DXY_20d_pct', np.nan):5.2f}%)")
    print(f"  Oil          {row['OIL']:7.2f}   (20d Δ: {row.get('OIL_20d_pct', np.nan):5.2f}%  3d: {row.get('OIL_3d_pct', np.nan):5.2f}%)")
    print(
        f"  SPY / 50 / 200         {row['SPY']:6.2f} / "
        f"{row.get('SPY_50', np.nan):6.2f} / {row.get('SPY_200', np.nan):6.2f}"
    )

    print("─" * 84)
    print("Divergences:")
    if summary["divergences"]:
        for d in summary["divergences"]:
            print(f"  • {d}")
    else:
        print("  • None")

    print("─" * 84)
    print("Notes / Warnings:")
    if summary["notes"]:
        for n in summary["notes"]:
            print(f"  • {n}")
    else:
        print("  • No major warnings")

    print("═" * 84 + "\n")

    save_state(summary)


# ────────────────────────────────────────────────
# MAIN
# ────────────────────────────────────────────────

def main() -> None:
    try:
        df = load_dataset()
        df = add_features(df)

        if len(df) < 260:
            print("Not enough data after loading.")
            return

        summary = compute_regime(df)
        print_report(summary)

    except KeyboardInterrupt:
        print("\nInterrupted.")
    except Exception as e:
        import traceback
        print(f"\nFatal error: {e}")
        traceback.print_exc()


if __name__ == "__main__":
    main()
