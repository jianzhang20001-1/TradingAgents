"""Automated narration/report generation for TradingAgents CLI outputs."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _safe_text(value: Any, default: str = "N/A") -> str:
    if value is None:
        return default
    text = str(value).strip()
    return text if text else default


def _extract_key_risks(final_state: Dict[str, Any]) -> List[str]:
    risks: List[str] = []
    risk_state = final_state.get("risk_debate_state") or {}
    candidates = [
        risk_state.get("aggressive_history", ""),
        risk_state.get("neutral_history", ""),
        risk_state.get("conservative_history", ""),
        risk_state.get("judge_decision", ""),
        final_state.get("news_report", ""),
    ]
    risk_keywords = (
        "risk",
        "volatil",
        "uncertain",
        "downside",
        "drawdown",
        "liquidity",
        "valuation",
        "recession",
        "inflation",
        "geopolit",
    )
    for block in candidates:
        if not block:
            continue
        lines = [line.strip("- ").strip() for line in str(block).splitlines()]
        for line in lines:
            lower = line.lower()
            if len(line) < 20:
                continue
            if any(k in lower for k in risk_keywords):
                risks.append(line)
            if len(risks) >= 4:
                return risks
    return risks


def _get_chart_specs() -> List[Dict[str, str]]:
    return [
        {
            "key": "price_trend",
            "filename": "price_trend.png",
            "title": "Figure 1. Price Trend",
            "meaning": (
                "Shows the close-price trend around the analysis window to provide"
                " market context and technical phase before interpreting the final recommendation."
            ),
            "limitation": "Describes historical/known price trajectory only; not a trading recommendation or guaranteed forecast.",
        },
        {
            "key": "portfolio_performance",
            "filename": "portfolio_performance.png",
            "title": "Figure 2. Illustrative Portfolio Performance",
            "meaning": (
                "Shows an illustrative return path using rating-mapped exposure versus"
                " buy-and-hold to explain potential differences under alternative position sizing."
            ),
            "limitation": (
                "This is an illustrative proxy, not a strict backtest; it excludes transaction costs,"
                " slippage, and corporate actions."
            ),
        },
        {
            "key": "agent_consensus",
            "filename": "agent_consensus.png",
            "title": "Figure 3. Agent Consensus",
            "meaning": (
                "Shows heuristic stance scores (bullish vs bearish direction) extracted from"
                " multi-agent texts to highlight agreement/disagreement strength."
            ),
            "limitation": "Scores are keyword-based heuristics, not model-native confidence.",
        },
    ]


def _load_chart_manifest(path: Optional[Path]) -> Dict[str, Any]:
    if path is None:
        return {}
    p = Path(path)
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _build_visual_evidence(
    report_dir: Path, chart_manifest: Dict[str, Any]
) -> Tuple[str, Dict[str, Any]]:
    charts = chart_manifest.get("charts", {}) if chart_manifest else {}
    errors = chart_manifest.get("errors", {}) if chart_manifest else {}
    visual_meta: Dict[str, Any] = {"figures": []}

    lines: List[str] = ["## Visual Evidence", ""]
    for spec in _get_chart_specs():
        key = spec["key"]
        filename = spec["filename"]
        figure_meta: Dict[str, Any] = {"key": key, "title": spec["title"], "inserted": False}

        lines.append(f"### {spec['title']}")
        chart_abs = charts.get(key)
        chart_path = Path(chart_abs) if chart_abs else (report_dir.parent / "charts" / filename)
        if chart_path.exists():
            rel = Path(os.path.relpath(chart_path, start=report_dir))
            lines.append(f"![{key}]({rel.as_posix()})")
            lines.append("")
            lines.append(f"- Meaning: {spec['meaning']}")
            lines.append(f"- Limitation: {spec['limitation']}")
            lines.append("")
            figure_meta["inserted"] = True
            figure_meta["path"] = rel.as_posix()
        else:
            reason = errors.get(key, "chart file missing")
            lines.append(f"Skipped: {reason}")
            lines.append("")
            lines.append(f"- Meaning (intended): {spec['meaning']}")
            lines.append(f"- Limitation: {spec['limitation']}")
            lines.append("")
            figure_meta["skip_reason"] = reason

        visual_meta["figures"].append(figure_meta)

    return "\n".join(lines).strip() + "\n", visual_meta


def generate_narration_reports(
    ticker: str,
    analysis_date: str,
    final_state: Dict[str, Any],
    decision: str,
    report_dir: Path,
    stats: Optional[Dict[str, Any]] = None,
    chart_manifest_path: Optional[Path] = None,
) -> Dict[str, Path]:
    """Generate narration markdown outputs and manifest under report_dir."""
    report_dir = Path(report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    stats = stats or {}
    chart_manifest = _load_chart_manifest(chart_manifest_path)

    decision_text = _safe_text(decision, "UNKNOWN")
    market_report = _safe_text(final_state.get("market_report"))
    sentiment_report = _safe_text(final_state.get("sentiment_report"))
    news_report = _safe_text(final_state.get("news_report"))
    fundamentals_report = _safe_text(final_state.get("fundamentals_report"))
    trader_plan = _safe_text(final_state.get("trader_investment_plan"))
    risk_state = final_state.get("risk_debate_state") or {}
    portfolio_decision = _safe_text(risk_state.get("judge_decision"))
    research_state = final_state.get("investment_debate_state") or {}
    research_decision = _safe_text(research_state.get("judge_decision"))

    risks = _extract_key_risks(final_state)
    if not risks:
        risks = ["No explicit risk bullet detected in the available agent outputs."]

    visual_section, visual_meta = _build_visual_evidence(report_dir, chart_manifest)

    exec_lines = [
        "# Executive Summary",
        "",
        f"- Ticker: `{ticker}`",
        f"- Analysis Date: `{analysis_date}`",
        f"- Final Recommendation: `{decision_text}`",
        "",
        "## Final Recommendation",
        f"The portfolio-level decision is **{decision_text}** based on the multi-agent synthesis.",
        "",
        "## Key Evidence by Agent Team",
        f"- Analyst Team: market/sentiment/news/fundamentals reports were consolidated for `{ticker}`.",
        f"- Research Manager: {_safe_text(research_decision)}",
        f"- Trader Plan: {_safe_text(trader_plan)}",
        f"- Portfolio Manager: {_safe_text(portfolio_decision)}",
        "",
        "## Risk and Uncertainty",
    ]
    exec_lines.extend([f"- {r}" for r in risks[:3]])
    exec_lines.extend(
        [
            "",
            "## Scenario & Action Plan (Near-term)",
            "- Base case: follow the final recommendation with staged execution checks.",
            "- Adverse case: reduce exposure if risk signals intensify or consensus weakens.",
            "- Monitoring: re-run analysis on material news/events or weekly cadence.",
            "",
        ]
    )
    executive_text = "\n".join(exec_lines)

    full_lines = [
        f"# Automated Narration Report: {ticker}",
        "",
        f"Generated at (UTC): {datetime.now(timezone.utc).isoformat()}",
        f"Analysis Date: `{analysis_date}`",
        "",
        "## Final Recommendation",
        f"- Extracted decision: `{decision_text}`",
        f"- Portfolio manager decision text: {_safe_text(portfolio_decision)}",
        "",
        visual_section.rstrip(),
        "",
        "## Key Evidence by Agent Team",
        "### Analyst Team",
        f"- Market Analyst: {_safe_text(market_report)}",
        f"- Social Analyst: {_safe_text(sentiment_report)}",
        f"- News Analyst: {_safe_text(news_report)}",
        f"- Fundamentals Analyst: {_safe_text(fundamentals_report)}",
        "",
        "### Research Team",
        f"- Research Manager: {_safe_text(research_decision)}",
        "",
        "### Trading Team",
        f"- Trader: {_safe_text(trader_plan)}",
        "",
        "## Risk and Uncertainty",
    ]
    full_lines.extend([f"- {r}" for r in risks])
    full_lines.extend(
        [
            "",
            "## Scenario & Action Plan (Near-term)",
            "- Execution suggestion: apply staged position sizing and verify liquidity conditions.",
            "- Reassessment trigger: major earnings/news shock or rapid volatility regime shift.",
            "- Operational cadence: daily quick scan + weekly full rerun.",
            "",
            "## Traceability Appendix",
            f"- Source reports directory: `{report_dir.as_posix()}`",
            f"- Charts manifest: `{_safe_text(chart_manifest_path, 'not available')}`",
            "- Chart semantics are aligned with `cli/chart_generation.py` definitions.",
            f"- Runtime stats snapshot: `{json.dumps(stats, ensure_ascii=True)}`",
            "",
            "## Disclaimer",
            "This report is generated for research and decision-support illustration only, not investment advice.",
            "",
        ]
    )
    full_text = "\n".join(full_lines)

    exec_path = report_dir / "narration_executive_summary.md"
    full_path = report_dir / "narration_full_report.md"
    manifest_path = report_dir / "narration_manifest.json"

    exec_path.write_text(executive_text, encoding="utf-8")
    full_path.write_text(full_text, encoding="utf-8")

    narration_manifest = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "ticker": ticker,
        "analysis_date": analysis_date,
        "decision": decision_text,
        "output_files": {
            "executive_summary": str(exec_path.resolve()),
            "full_report": str(full_path.resolve()),
        },
        "inputs": {
            "chart_manifest_path": str(chart_manifest_path) if chart_manifest_path else None,
            "chart_manifest_loaded": bool(chart_manifest),
        },
        "visual_evidence": visual_meta,
        "stats": stats,
    }
    manifest_path.write_text(json.dumps(narration_manifest, indent=2), encoding="utf-8")

    return {
        "executive_summary": exec_path,
        "full_report": full_path,
        "manifest": manifest_path,
    }
