"""Generate Task.md charts: price trend, illustrative portfolio performance, agent consensus.

Charts are heuristic / illustrative; see charts_manifest.json and README for assumptions.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Portfolio proxy: forward trading days after analysis_date (illustrative only)
PORTFOLIO_FORWARD_TRADING_DAYS = 60
# Price history window (trading rows), capped by available data
PRICE_LOOKBACK_ROWS = 252

_BULLISH = re.compile(
    r"\b(bullish|outperform|upgrade|beat estimates|positive momentum|buy|long|uptrend|rally|growth|strong demand)\b",
    re.I,
)
_BEARISH = re.compile(
    r"\b(bearish|underperform|downgrade|miss estimates|negative|sell|short|downtrend|decline|weakness|recession|risk-off)\b",
    re.I,
)
_HEDGE = re.compile(
    r"\b(may|might|could|uncertain|unclear|possibly|perhaps|volatile|volatility)\b",
    re.I,
)


def _normalize_decision(decision: str) -> str:
    if decision is None:
        return ""
    s = str(decision).strip().upper()
    # Take first token if model returned extra text
    parts = s.replace("\n", " ").split()
    return parts[0] if parts else ""


def _decision_weight(decision: str) -> Optional[float]:
    """Strategy weight vs benchmark (1.0 = full equity, 0 = cash)."""
    d = _normalize_decision(decision)
    if d in ("BUY", "OVERWEIGHT"):
        return 1.0
    if d == "HOLD":
        return 0.5
    if d in ("UNDERWEIGHT", "SELL"):
        return 0.0
    return None


def _decision_direction_score(decision: str) -> Optional[float]:
    """Numeric stance for consensus chart (-1 bearish .. +1 bullish)."""
    d = _normalize_decision(decision)
    mapping = {
        "BUY": 1.0,
        "OVERWEIGHT": 0.75,
        "HOLD": 0.0,
        "UNDERWEIGHT": -0.75,
        "SELL": -1.0,
    }
    return mapping.get(d)


def _text_stance_scores(text: Optional[str]) -> Tuple[float, float]:
    """Return (direction_score [-1,1], confidence_proxy [0,1]) from keyword heuristics."""
    if not text or not str(text).strip():
        return 0.0, 0.0
    t = str(text)
    bull = len(_BULLISH.findall(t))
    bear = len(_BEARISH.findall(t))
    hedge = len(_HEDGE.findall(t))
    denom = max(1, bull + bear)
    raw = (bull - bear) / denom
    direction = max(-1.0, min(1.0, raw))
    # Confidence: stronger when clear stance words exist; hedge words reduce slightly
    base = min(1.0, (bull + bear) / 12.0)
    conf = max(0.0, min(1.0, base * (1.0 - 0.05 * min(hedge, 5))))
    return direction, conf


def _save_price_trend(
    ticker: str,
    analysis_date: str,
    out_path: Path,
) -> Optional[str]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import pandas as pd

    from tradingagents.dataflows.stockstats_utils import load_ohlcv

    try:
        df = load_ohlcv(ticker.upper(), analysis_date)
    except Exception as e:
        return f"load_ohlcv failed: {e}"

    if df is None or df.empty or "Close" not in df.columns:
        return "no OHLCV data"

    df = df.sort_values("Date").copy()
    tail = df.tail(min(PRICE_LOOKBACK_ROWS, len(df)))

    fig, ax = plt.subplots(figsize=(10, 4))
    ax.plot(tail["Date"], tail["Close"], color="#1f77b4", linewidth=1.2)
    ax.set_title(f"Close price — {ticker.upper()} (through {analysis_date})")
    ax.set_xlabel("Date")
    ax.set_ylabel("Close")
    ax.grid(True, alpha=0.3)
    fig.autofmt_xdate()
    fig.tight_layout()
    try:
        fig.savefig(out_path, dpi=120)
    finally:
        plt.close(fig)
    return None


def _save_portfolio_performance(
    ticker: str,
    analysis_date: str,
    decision: str,
    out_path: Path,
) -> Tuple[Optional[str], Dict[str, Any]]:
    """Illustrative cumulative return vs benchmark with forward/backward fallback."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import pandas as pd

    from tradingagents.dataflows.stockstats_utils import load_ohlcv

    meta: Dict[str, Any] = {
        "forward_trading_days_cap": PORTFOLIO_FORWARD_TRADING_DAYS,
        "fallback_mode": "forward",
        "assumption": (
            "Illustrative proxy: benchmark = full equity from T+1; strategy scales daily "
            "returns by weight from rating (BUY/OVERWEIGHT=100%, HOLD=50%, "
            "UNDERWEIGHT/SELL=cash). Not a real portfolio or transaction-cost model."
        ),
    }

    end_load = date.today().isoformat()
    try:
        df = load_ohlcv(ticker.upper(), end_load)
    except Exception as e:
        return f"load_ohlcv failed: {e}", meta

    if df is None or df.empty or "Close" not in df.columns:
        return "no OHLCV data", meta

    df["Date"] = pd.to_datetime(df["Date"])
    cutoff = pd.Timestamp(analysis_date)
    fwd = df[df["Date"] > cutoff].sort_values("Date")
    using_fallback = False
    if len(fwd) < 2:
        # Fallback: use trailing window ending at analysis_date so chart is still generated.
        # This is explicitly labeled in title/manifest as backward proxy.
        fwd = df[df["Date"] <= cutoff].sort_values("Date").tail(
            PORTFOLIO_FORWARD_TRADING_DAYS + 1
        )
        using_fallback = True

    if len(fwd) < 2:
        return "insufficient rows for both forward and backward proxy", meta

    ret = fwd["Close"].pct_change().fillna(0.0)
    bench = (1.0 + ret).cumprod() - 1.0

    w = _decision_weight(decision)
    meta["strategy_weight"] = w
    meta["actual_forward_rows"] = int(len(fwd))
    meta["first_forward_date"] = fwd["Date"].iloc[0].strftime("%Y-%m-%d")
    meta["last_forward_date"] = fwd["Date"].iloc[-1].strftime("%Y-%m-%d")
    if using_fallback:
        meta["fallback_mode"] = "backward"
        meta["note"] = (
            "Forward data unavailable (e.g., analysis_date near today). "
            "Used trailing historical window ending at analysis_date."
        )

    fig, ax = plt.subplots(figsize=(10, 4))
    ax.plot(fwd["Date"], bench, label="Benchmark (buy & hold)", color="#2ca02c")

    if w is not None:
        strat_ret = ret * w
        strat = (1.0 + strat_ret).cumprod() - 1.0
        ax.plot(fwd["Date"], strat, label=f"Strategy proxy (weight={w})", color="#ff7f0e")
    else:
        meta["note"] = "Unknown rating; benchmark only."

    ax.axvline(x=cutoff, color="gray", linestyle="--", linewidth=0.8, alpha=0.7)
    if using_fallback:
        ax.set_title(
            f"Illustrative backward proxy through {analysis_date} — {ticker.upper()}"
        )
    else:
        ax.set_title(
            f"Illustrative performance after {analysis_date} — {ticker.upper()}"
        )
    ax.set_xlabel("Date")
    ax.set_ylabel("Cumulative return")
    ax.legend(loc="best")
    ax.grid(True, alpha=0.3)
    fig.autofmt_xdate()
    fig.tight_layout()
    try:
        fig.savefig(out_path, dpi=120)
    finally:
        plt.close(fig)
    return None, meta


def _save_agent_consensus(
    final_state: Dict[str, Any],
    decision: str,
    out_path: Path,
) -> Optional[str]:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    rows: List[Tuple[str, float, float]] = []

    sections = [
        ("Market Analyst", final_state.get("market_report")),
        ("Social Analyst", final_state.get("sentiment_report")),
        ("News Analyst", final_state.get("news_report")),
        ("Fundamentals Analyst", final_state.get("fundamentals_report")),
    ]
    for label, text in sections:
        if text:
            d, c = _text_stance_scores(text if isinstance(text, str) else str(text))
            rows.append((label, d, c))

    inv = final_state.get("investment_debate_state") or {}
    if inv.get("judge_decision"):
        d, c = _text_stance_scores(inv["judge_decision"])
        rows.append(("Research Manager", d, c))

    risk = final_state.get("risk_debate_state") or {}
    if risk.get("judge_decision"):
        d, c = _text_stance_scores(risk["judge_decision"])
        rows.append(("Portfolio Manager (risk judge)", d, c))

    fs = _decision_direction_score(decision)
    if fs is not None:
        rows.append(("Extracted rating (signal processor)", fs, 0.9))

    if not rows:
        return "no agent texts for consensus"

    labels = [r[0] for r in rows]
    scores = [r[1] for r in rows]
    confs = [r[2] for r in rows]

    y = range(len(labels))
    fig, ax = plt.subplots(figsize=(10, max(4, 0.45 * len(labels))))
    colors = ["#1f77b4" if s >= 0 else "#d62728" for s in scores]
    ax.barh(list(y), scores, color=colors, alpha=0.85)
    ax.set_yticks(list(y))
    ax.set_yticklabels(labels)
    ax.axvline(0, color="black", linewidth=0.6)
    ax.set_xlim(-1.15, 1.15)
    ax.set_xlabel("Direction score (heuristic keywords; -1 bearish … +1 bullish)")
    ax.set_title("Agent consensus / stance indicators (heuristic)")
    # annotate confidence
    for i, (s, cf) in enumerate(zip(scores, confs)):
        if cf > 0:
            ax.text(
                s + 0.02 if s >= 0 else s - 0.02,
                i,
                f" c={cf:.2f}",
                va="center",
                ha="left" if s >= 0 else "right",
                fontsize=8,
                color="dimgray",
            )
    fig.tight_layout()
    try:
        fig.savefig(out_path, dpi=120)
    finally:
        plt.close(fig)
    return None


def generate_task_charts(
    ticker: str,
    analysis_date: str,
    final_state: Dict[str, Any],
    decision: str,
    output_dir: Path,
    stats: Optional[Dict[str, Any]] = None,
) -> Path:
    """Write PNGs and charts_manifest.json under output_dir. Does not raise."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    manifest: Dict[str, Any] = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "ticker": ticker,
        "analysis_date": analysis_date,
        "decision_raw": str(decision).strip(),
        "decision_normalized": _normalize_decision(decision),
        "consensus_note": (
            "Direction scores use English keyword heuristics on agent texts; "
            "not model-native confidence."
        ),
        "charts": {},
        "errors": {},
        "stats": stats or {},
    }

    price_path = output_dir / "price_trend.png"
    err = _save_price_trend(ticker, analysis_date, price_path)
    if err:
        manifest["errors"]["price_trend"] = err
        logger.warning("price_trend chart skipped: %s", err)
    else:
        manifest["charts"]["price_trend"] = str(price_path.resolve())

    port_path = output_dir / "portfolio_performance.png"
    err_p, port_meta = _save_portfolio_performance(ticker, analysis_date, decision, port_path)
    manifest["portfolio_proxy"] = port_meta
    if err_p:
        manifest["errors"]["portfolio_performance"] = err_p
        logger.warning("portfolio_performance chart skipped: %s", err_p)
    else:
        manifest["charts"]["portfolio_performance"] = str(port_path.resolve())

    cons_path = output_dir / "agent_consensus.png"
    err_c = _save_agent_consensus(final_state, decision, cons_path)
    if err_c:
        manifest["errors"]["agent_consensus"] = err_c
        logger.warning("agent_consensus chart skipped: %s", err_c)
    else:
        manifest["charts"]["agent_consensus"] = str(cons_path.resolve())

    manifest_path = output_dir / "charts_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path
