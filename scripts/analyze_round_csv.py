#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd


WHEEL_AREAS = [
    ("5倍", "5倍A", "bet_5a", 5),
    ("5倍.1", "5倍B", "bet_5b", 5),
    ("5倍.2", "5倍C", "bet_5c", 5),
    (" 5倍", "5倍D", "bet_5d", 5),
    ("45倍", "45倍", "bet_45", 45),
    ("25倍", "25倍", "bet_25", 25),
    ("15倍", "15倍", "bet_15", 15),
    ("10倍", "10倍", "bet_10", 10),
]


def compact_int(value: float) -> str:
    sign = "-" if value < 0 else ""
    value = abs(float(value))
    if value >= 1_000_000_000:
        return f"{sign}{value / 1_000_000_000:.2f}B"
    if value >= 1_000_000:
        return f"{sign}{value / 1_000_000:.2f}M"
    if value >= 1_000:
        return f"{sign}{value / 1_000:.1f}k"
    return f"{sign}{value:.0f}"


def pct(value: float, digits: int = 2) -> str:
    return f"{value * 100:.{digits}f}%"


def clean_name(value: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", value.strip())
    return stem.strip("_") or "round_report"


def json_safe(value: Any) -> Any:
    if pd.isna(value):
        return None
    if hasattr(value, "item"):
        return value.item()
    return value


def frame_records(frame: pd.DataFrame, cols: list[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in frame[cols].to_dict(orient="records"):
        rows.append({key: json_safe(value) for key, value in row.items()})
    return rows


def longest_streak(mask: pd.Series) -> dict[str, int | None]:
    best = 0
    best_start = None
    best_end = None
    cur = 0
    cur_start = None
    for pos, flag in enumerate(mask.to_list(), start=1):
        if flag:
            if cur == 0:
                cur_start = pos
            cur += 1
            if cur > best:
                best = cur
                best_start = cur_start
                best_end = pos
        else:
            cur = 0
    return {"length": best, "start_spin": best_start, "end_spin": best_end}


def infer_wheel_result(row: pd.Series) -> tuple[str, str]:
    payout = float(row["payout"])
    if payout == 0:
        return "未派奖", "无派彩"
    matches: list[tuple[str, int]] = []
    for _, label, col, multiplier in WHEEL_AREAS:
        stake = float(row.get(col, 0) or 0)
        if stake > 0 and abs(stake * multiplier - payout) < 1e-9:
            matches.append((label, multiplier))
    multipliers = sorted({multiplier for _, multiplier in matches})
    if len(multipliers) == 1:
        return f"{multipliers[0]}倍", "/".join(label for label, _ in matches)
    if len(multipliers) > 1:
        return "多倍率可匹配", "/".join(label for label, _ in matches)
    return "未匹配", "派彩无法由单一下注格 stake*倍率 精确反推"


def detect_mode(columns: set[str]) -> str:
    if {"系统轮数", "返奖率"}.issubset(columns):
        return "wheel"
    if {"RTP", "是否调控"}.issubset(columns):
        return "slots"
    if "返奖率" in columns:
        return "wheel"
    if "RTP" in columns:
        return "slots"
    return "generic"


def thin(frame: pd.DataFrame, max_rows: int, extra_indexes: set[int] | None = None) -> pd.DataFrame:
    if len(frame) <= max_rows:
        return frame.copy()
    extra_indexes = extra_indexes or set()
    step_indexes = set(int(round(i * (len(frame) - 1) / (max_rows - 1))) for i in range(max_rows))
    keep = sorted((step_indexes | extra_indexes) & set(frame.index))
    return frame.loc[keep].copy()


def build_markdown(summary: dict[str, Any], mode_label: str) -> str:
    biggest = summary["biggest_hit"]
    lines = [
        f"# {mode_label}玩家逐轮盈利与 RTP 分析",
        "",
        "## Executive Summary",
        (
            f"- 样本 {summary['row_count']:,} 轮，总投注 {compact_int(summary['total_bet'])}，"
            f"总派彩 {compact_int(summary['total_payout'])}，观察 RTP **{pct(summary['observed_rtp'])}**，"
            f"玩家逐轮净赢 **{compact_int(summary['player_net'])}**。"
        ),
        (
            f"- 最大赢钱轮在 {biggest['label']}，下注 {compact_int(biggest['bet'])}，"
            f"派彩 {compact_int(biggest['payout'])}，单轮净赢 {compact_int(biggest['player_net'])}。"
        ),
        (
            f"- 剔除前三大赢钱轮后，玩家净赢变为 {compact_int(summary['net_without_top3'])}，"
            f"RTP 为 **{pct(summary['rtp_without_top3'])}**；最大累计回撤 {compact_int(summary['max_drawdown'])}。"
        ),
        (
            f"- 0 派奖率 {pct(summary['zero_return_rate'], 1)}，净盈利轮占比 "
            f"{pct(summary['net_positive_rate'], 1)}，净亏轮占比 {pct(summary['net_loss_rate'], 1)}。"
        ),
    ]
    if summary.get("blacklist_rows") is not None:
        lines.append(f"- 黑名单标记轮数 {summary['blacklist_rows']}，需要结合策略日志判断影响。")
    if summary.get("control_rows") is not None:
        lines.append(f"- 调控标记轮数 {summary['control_rows']}，需要结合策略日志判断影响。")
    lines.append(
        f"- 余额非游戏结算跳变 {summary['external_transition_count']} 次，合计 "
        f"{compact_int(summary['external_delta_sum'])}；应与账户流水分开核对。"
    )
    return "\n".join(lines) + "\n"


def build_artifact(
    summary: dict[str, Any],
    datasets: dict[str, list[dict[str, Any]]],
    source_csv: Path,
    generated_at: str,
    mode_label: str,
) -> dict[str, Any]:
    title = f"{mode_label}玩家逐轮盈利与 RTP 分析"
    source_id = "source_round_csv"
    order_clause = "日期 ASC"
    if summary["mode"] == "wheel":
        order_clause = "日期 ASC, 系统轮数 ASC"
    source = {
        "id": source_id,
        "label": source_csv.name,
        "path": str(source_csv),
        "query": {
            "engine": "local_csv_python",
            "language": "python/pandas",
            "sql": f"SELECT * FROM read_csv_auto('{source_csv}', header=true) ORDER BY {order_clause};",
            "description": "Read the exported per-round game CSV and derive payout, player net, cumulative RTP, rolling RTP, segment summaries, driver summaries, and balance reconciliation checks.",
            "executed_at": generated_at,
            "tables_used": [str(source_csv)],
        },
    }
    cards = [
        {
            "id": "card_rtp",
            "dataset": "kpi",
            "metrics": [
                {"label": "观察 RTP", "field": "observed_rtp", "format": "percent"},
                {"label": "总投注", "field": "total_bet", "format": "compact"},
                {"label": "轮数", "field": "rounds", "format": "number"},
            ],
        },
        {
            "id": "card_net",
            "dataset": "kpi",
            "metrics": [
                {"label": "玩家净赢", "field": "player_net", "format": "compact", "signed": True},
                {"label": "剔除前三大赢轮后", "field": "net_without_top3", "format": "compact", "signed": True},
                {"label": "最大回撤", "field": "max_drawdown", "format": "compact", "signed": True},
            ],
        },
    ]
    charts = [
        {
            "id": "chart_profit_curve",
            "title": "累计玩家净赢曲线",
            "subtitle": "正数代表玩家从本游戏逐轮结算中盈利",
            "type": "line",
            "intent": "trend",
            "dataset": "profit_curve",
            "sourceId": source_id,
            "encodings": {
                "x": {"field": "spin", "type": "quantitative", "label": "轮次"},
                "y": {"field": "cum_player_net", "type": "quantitative", "format": "compact", "label": "累计净赢"},
                "tooltip": [
                    {"field": "label", "type": "text", "label": "记录"},
                    {"field": "player_net", "type": "quantitative", "format": "compact", "label": "本轮净赢"},
                ],
            },
            "referenceLines": [{"axis": "y", "value": 0, "label": "盈亏平衡", "lineStyle": "dashed"}],
        },
        {
            "id": "chart_rtp_curve",
            "title": "累计与滚动 RTP 曲线",
            "subtitle": "滚动 RTP 用于观察短期波动，累计 RTP 用于观察整体结算",
            "type": "line",
            "intent": "trend",
            "dataset": "rtp_curve",
            "sourceId": source_id,
            "encodings": {
                "x": {"field": "spin", "type": "quantitative", "label": "轮次"},
                "y": {"field": "rtp", "type": "quantitative", "format": "percent", "label": "RTP"},
                "color": {"field": "series", "type": "nominal", "label": "口径"},
                "tooltip": [
                    {"field": "label", "type": "text", "label": "记录"},
                    {"field": "rtp", "type": "quantitative", "format": "percent", "label": "RTP"},
                ],
            },
            "referenceLines": [{"axis": "y", "value": 1, "label": "100% RTP", "lineStyle": "dashed"}],
        },
        {
            "id": "chart_segment_net",
            "title": "分段玩家净赢亏",
            "subtitle": "按日期或会话拆分，定位主要盈利/亏损阶段",
            "type": "bar",
            "intent": "comparison",
            "dataset": "segment_summary",
            "sourceId": source_id,
            "options": {"orientation": "vertical", "grouping": "grouped"},
            "encodings": {
                "x": {"field": "segment", "type": "ordinal", "label": "分段"},
                "y": {"field": "player_net", "type": "quantitative", "format": "compact", "label": "玩家净赢"},
                "tooltip": [
                    {"field": "rounds", "type": "quantitative", "format": "number", "label": "轮数"},
                    {"field": "observed_rtp", "type": "quantitative", "format": "percent", "label": "RTP"},
                ],
            },
            "referenceLines": [{"axis": "y", "value": 0, "label": "盈亏平衡", "lineStyle": "dashed"}],
        },
        {
            "id": "chart_driver_net",
            "title": "主要结果/下注档贡献",
            "subtitle": "解释最终盈亏由哪些命中结果或下注档位驱动",
            "type": "bar",
            "intent": "comparison",
            "dataset": "driver_summary",
            "sourceId": source_id,
            "options": {"orientation": "vertical", "grouping": "grouped"},
            "encodings": {
                "x": {"field": "driver", "type": "ordinal", "label": "驱动项"},
                "y": {"field": "player_net", "type": "quantitative", "format": "compact", "label": "玩家净赢"},
                "tooltip": [
                    {"field": "rounds", "type": "quantitative", "format": "number", "label": "轮数"},
                    {"field": "observed_rtp", "type": "quantitative", "format": "percent", "label": "RTP"},
                ],
            },
            "referenceLines": [{"axis": "y", "value": 0, "label": "盈亏平衡", "lineStyle": "dashed"}],
        },
    ]
    tables = [
        {
            "id": "table_segment_summary",
            "title": "分段汇总",
            "dataset": "segment_summary",
            "sourceId": source_id,
            "defaultSort": {"field": "segment", "direction": "asc"},
            "columns": [
                {"field": "segment", "label": "分段", "type": "text"},
                {"field": "rounds", "label": "轮数", "format": "number", "type": "number"},
                {"field": "total_bet", "label": "投注", "format": "compact", "type": "number"},
                {"field": "payout", "label": "派彩", "format": "compact", "type": "number"},
                {"field": "player_net", "label": "玩家净赢", "format": "compact", "type": "number", "movement": True},
                {"field": "observed_rtp", "label": "RTP", "format": "percent", "type": "number"},
            ],
        },
        {
            "id": "table_top_events",
            "title": "最大赢钱/输钱轮",
            "dataset": "top_events",
            "sourceId": source_id,
            "defaultSort": {"field": "player_net", "direction": "desc"},
            "columns": [
                {"field": "event_type", "label": "类型", "type": "text"},
                {"field": "spin", "label": "轮次", "format": "number", "type": "number"},
                {"field": "label", "label": "记录", "type": "text"},
                {"field": "bet", "label": "下注", "format": "compact", "type": "number"},
                {"field": "payout", "label": "派彩", "format": "compact", "type": "number"},
                {"field": "single_round_rtp", "label": "单轮 RTP", "format": "percent", "type": "number"},
                {"field": "player_net", "label": "玩家净赢", "format": "compact", "type": "number", "movement": True},
            ],
        },
    ]
    body = build_markdown(summary, mode_label)
    manifest = {
        "version": 1,
        "surface": "report",
        "title": title,
        "description": f"基于 {source_csv.name} 的轻量玩家逐轮盈利与 RTP 分析。",
        "generatedAt": generated_at,
        "sources": [source],
        "cards": cards,
        "charts": charts,
        "tables": tables,
        "blocks": [
            {"id": "title", "type": "markdown", "body": f"# {title}"},
            {"id": "summary", "type": "markdown", "body": body.replace(f"# {title}\n\n", "")},
            {"id": "metric_strip", "type": "metric-strip", "cardIds": ["card_rtp", "card_net"]},
            {"id": "profit_chart", "type": "chart", "chartId": "chart_profit_curve"},
            {"id": "rtp_chart", "type": "chart", "chartId": "chart_rtp_curve"},
            {"id": "segment_chart", "type": "chart", "chartId": "chart_segment_net"},
            {"id": "segment_table", "type": "table", "tableId": "table_segment_summary"},
            {"id": "driver_chart", "type": "chart", "chartId": "chart_driver_net"},
            {"id": "top_events_table", "type": "table", "tableId": "table_top_events"},
        ],
    }
    snapshot = {"version": 1, "generatedAt": generated_at, "status": "ready", "datasets": datasets}
    return {"manifest": manifest, "snapshot": snapshot}


def analyze(source_csv: Path, output_dir: Path, max_curve_points: int) -> dict[str, Any]:
    generated_at = datetime.now(timezone.utc).isoformat()
    raw = pd.read_csv(source_csv)
    raw["source_order"] = range(len(raw))
    mode = detect_mode(set(raw.columns))
    mode_label = {"slots": "Slots", "wheel": "转盘派奖", "generic": "游戏"}[mode]

    rename = {
        "日期": "raw_time",
        "下注额度": "bet",
        "玩家剩余金币": "balance",
        "系统盈利金额": "system_profit",
        "RTP": "reported_rtp",
        "返奖率": "reported_rtp",
        "是否调控": "is_control",
        "黑名单": "blacklist",
        "白名单": "whitelist",
        "系统轮数": "round_no",
    }
    if mode == "wheel":
        rename.update({source: clean for source, _, clean, _ in WHEEL_AREAS if source in raw.columns})
    df = raw.rename(columns=rename).copy()

    if "bet" not in df or "system_profit" not in df:
        raise ValueError("CSV must include 下注额度 and 系统盈利金额 columns.")

    if mode == "wheel" and "round_no" in df:
        df["sort_dt"] = pd.to_datetime(df["raw_time"], errors="coerce")
        df = df.sort_values(["sort_dt", "round_no", "source_order"]).reset_index(drop=True)
        df["label"] = df["raw_time"].astype(str) + " / #" + df["round_no"].astype(str)
    else:
        df["sort_dt"] = pd.to_datetime(df["raw_time"], errors="coerce")
        df = df.sort_values(["sort_dt", "source_order"]).reset_index(drop=True)
        if df["sort_dt"].notna().any():
            df["label"] = df["sort_dt"].dt.strftime("%Y-%m-%d %H:%M:%S")
            df.loc[df["sort_dt"].isna(), "label"] = df.loc[df["sort_dt"].isna(), "raw_time"].astype(str)
        else:
            df["label"] = df["raw_time"].astype(str)

    df["spin"] = range(1, len(df) + 1)
    df["bet"] = pd.to_numeric(df["bet"], errors="coerce").fillna(0)
    df["system_profit"] = pd.to_numeric(df["system_profit"], errors="coerce").fillna(0)
    df["payout"] = df["bet"] - df["system_profit"]
    df["player_net"] = -df["system_profit"]
    df["single_round_rtp"] = df["payout"] / df["bet"].replace(0, pd.NA)
    df["cum_bet"] = df["bet"].cumsum()
    df["cum_payout"] = df["payout"].cumsum()
    df["cum_player_net"] = df["player_net"].cumsum()
    df["cum_rtp"] = df["cum_payout"] / df["cum_bet"].replace(0, pd.NA)
    short_window = 50 if len(df) < 1000 else 100
    long_window = 100 if len(df) < 1000 else 500
    df["rolling_short_rtp"] = (
        df["payout"].rolling(short_window, min_periods=max(10, short_window // 5)).sum()
        / df["bet"].rolling(short_window, min_periods=max(10, short_window // 5)).sum()
    )
    df["rolling_long_rtp"] = (
        df["payout"].rolling(long_window, min_periods=max(20, long_window // 5)).sum()
        / df["bet"].rolling(long_window, min_periods=max(20, long_window // 5)).sum()
    )
    if "balance" in df:
        df["balance"] = pd.to_numeric(df["balance"], errors="coerce")
        df["external_delta"] = df["balance"] - df["balance"].shift(1) - df["player_net"]
        df.loc[df["balance"].shift(1).isna(), "external_delta"] = pd.NA
    else:
        df["external_delta"] = pd.NA

    if mode == "wheel":
        area_cols = [clean for _, _, clean, _ in WHEEL_AREAS if clean in df]
        if area_cols:
            df["area_bet_sum"] = df[area_cols].sum(axis=1)
            df["area_bet_diff"] = df["bet"] - df["area_bet_sum"]
        result = df.apply(infer_wheel_result, axis=1, result_type="expand")
        df["driver"] = result[0]
        df["driver_detail"] = result[1]
    else:
        unique_bets = df["bet"].nunique(dropna=True)
        if unique_bets <= 12:
            df["driver"] = df["bet"].map(lambda v: f"{int(v):,}")
        elif len(df) > 20:
            bucket_count = min(8, unique_bets)
            buckets = pd.qcut(df["bet"], q=bucket_count, duplicates="drop")
            df["driver"] = buckets.map(lambda interval: f"{compact_int(interval.left)}-{compact_int(interval.right)}").astype(str)
        else:
            df["driver"] = df["bet"].map(lambda v: f"{int(v):,}")
        df["driver_detail"] = "下注档位"

    total_bet = float(df["bet"].sum())
    total_payout = float(df["payout"].sum())
    player_net = float(df["player_net"].sum())
    observed_rtp = total_payout / total_bet if total_bet else 0.0
    biggest_hit = df.loc[df["player_net"].idxmax()]
    biggest_loss = df.loc[df["player_net"].idxmin()]
    top3_idx = set(df.nlargest(min(3, len(df)), "player_net").index)
    without_top3 = df.drop(index=list(top3_idx))
    net_without_top3 = float(without_top3["player_net"].sum()) if len(without_top3) else 0.0
    rtp_without_top3 = (
        float(without_top3["payout"].sum() / without_top3["bet"].sum())
        if len(without_top3) and without_top3["bet"].sum()
        else 0.0
    )
    drawdown = df["cum_player_net"] - df["cum_player_net"].cummax()
    zero_streak = longest_streak(df["payout"] == 0)
    loss_streak = longest_streak(df["player_net"] < 0)

    df["segment"] = df["sort_dt"].dt.date.astype(str)
    if df["segment"].isna().any() or (df["segment"] == "NaT").any():
        df["segment"] = df["raw_time"].astype(str)

    summary = {
        "mode": mode,
        "source_csv": str(source_csv),
        "row_count": int(len(df)),
        "total_bet": total_bet,
        "total_payout": total_payout,
        "player_net": player_net,
        "observed_rtp": observed_rtp,
        "net_without_top3": net_without_top3,
        "rtp_without_top3": rtp_without_top3,
        "top3_net": float(df.loc[list(top3_idx), "player_net"].sum()) if top3_idx else 0.0,
        "max_drawdown": float(drawdown.min()) if len(df) else 0.0,
        "zero_return_rate": float((df["payout"] == 0).mean()) if len(df) else 0.0,
        "payout_hit_rate": float((df["payout"] > 0).mean()) if len(df) else 0.0,
        "net_positive_rate": float((df["player_net"] > 0).mean()) if len(df) else 0.0,
        "net_loss_rate": float((df["player_net"] < 0).mean()) if len(df) else 0.0,
        "longest_zero_return_streak": zero_streak,
        "longest_loss_streak": loss_streak,
        "external_transition_count": int((df["external_delta"].fillna(0).abs() > 1e-9).sum()),
        "external_delta_sum": float(df["external_delta"].fillna(0).sum()),
        "control_rows": int(df["is_control"].fillna(0).sum()) if "is_control" in df else None,
        "blacklist_rows": int(df["blacklist"].fillna(0).sum()) if "blacklist" in df else None,
        "biggest_hit": {
            "spin": int(biggest_hit["spin"]),
            "label": biggest_hit["label"],
            "bet": float(biggest_hit["bet"]),
            "payout": float(biggest_hit["payout"]),
            "single_round_rtp": float(biggest_hit["single_round_rtp"]),
            "player_net": float(biggest_hit["player_net"]),
            "driver": biggest_hit["driver"],
        },
        "biggest_loss": {
            "spin": int(biggest_loss["spin"]),
            "label": biggest_loss["label"],
            "bet": float(biggest_loss["bet"]),
            "payout": float(biggest_loss["payout"]),
            "single_round_rtp": float(biggest_loss["single_round_rtp"]),
            "player_net": float(biggest_loss["player_net"]),
            "driver": biggest_loss["driver"],
        },
    }

    top_idx = set(df.nlargest(min(8, len(df)), "player_net").index)
    low_idx = set(df.nsmallest(min(8, len(df)), "player_net").index)
    extra_idx = top_idx | low_idx | {0, len(df) - 1}
    curve = thin(df, max_curve_points, extra_idx)
    profit_curve = frame_records(curve, ["spin", "label", "bet", "payout", "player_net", "cum_player_net", "driver"])
    rtp_rows: list[dict[str, Any]] = []
    for series, col in [("累计 RTP", "cum_rtp"), (f"{short_window} 轮滚动 RTP", "rolling_short_rtp")]:
        for row in thin(df[df[col].notna()], max(8, max_curve_points // 2), extra_idx).itertuples(index=False):
            rtp_rows.append(
                {
                    "spin": int(row.spin),
                    "label": row.label,
                    "series": series,
                    "rtp": float(getattr(row, col)),
                }
            )

    segment_summary = (
        df.groupby("segment", as_index=False)
        .agg(rounds=("spin", "count"), total_bet=("bet", "sum"), payout=("payout", "sum"), player_net=("player_net", "sum"))
        .assign(observed_rtp=lambda x: x["payout"] / x["total_bet"].replace(0, pd.NA))
        .sort_values("segment")
    )
    driver_summary = (
        df.groupby("driver", as_index=False)
        .agg(rounds=("spin", "count"), total_bet=("bet", "sum"), payout=("payout", "sum"), player_net=("player_net", "sum"))
        .assign(observed_rtp=lambda x: x["payout"] / x["total_bet"].replace(0, pd.NA))
        .sort_values("player_net", ascending=False)
        .head(12)
    )
    top_events = pd.concat(
        [
            df.nlargest(min(5, len(df)), "player_net").assign(event_type="最大赢钱轮"),
            df.nsmallest(min(5, len(df)), "player_net").assign(event_type="最大输钱轮"),
        ],
        ignore_index=True,
    )
    top_events_records = frame_records(
        top_events,
        ["event_type", "spin", "label", "bet", "payout", "single_round_rtp", "player_net", "driver"],
    )
    datasets = {
        "kpi": [
            {
                "rounds": summary["row_count"],
                "total_bet": total_bet,
                "total_payout": total_payout,
                "observed_rtp": observed_rtp,
                "player_net": player_net,
                "net_without_top3": net_without_top3,
                "rtp_without_top3": rtp_without_top3,
                "top3_net": summary["top3_net"],
                "max_drawdown": summary["max_drawdown"],
            }
        ],
        "profit_curve": profit_curve,
        "rtp_curve": rtp_rows,
        "segment_summary": frame_records(segment_summary, ["segment", "rounds", "total_bet", "payout", "player_net", "observed_rtp"]),
        "driver_summary": frame_records(driver_summary, ["driver", "rounds", "total_bet", "payout", "player_net", "observed_rtp"]),
        "top_events": top_events_records,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    markdown = build_markdown(summary, mode_label)
    artifact = build_artifact(summary, datasets, source_csv, generated_at, mode_label)
    derived_cols = [
        "spin",
        "label",
        "bet",
        "payout",
        "player_net",
        "single_round_rtp",
        "cum_player_net",
        "cum_rtp",
        "driver",
        "driver_detail",
        "external_delta",
    ]
    if "balance" in df:
        derived_cols.insert(-1, "balance")
    df[derived_cols].to_csv(output_dir / "derived_rounds.csv", index=False)
    (output_dir / "analysis_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (output_dir / "report.md").write_text(markdown, encoding="utf-8")
    (output_dir / "artifact_payload.json").write_text(json.dumps(artifact, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return {
        **summary,
        "output_dir": str(output_dir),
        "artifact_payload": str(output_dir / "artifact_payload.json"),
        "report_md": str(output_dir / "report.md"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze one player game round CSV with low context usage.")
    parser.add_argument("csv", type=Path, help="Input round CSV path.")
    parser.add_argument("--out", type=Path, default=None, help="Output directory. Defaults to ./outputs/game_round_player_analysis/<csv-stem>.")
    parser.add_argument("--max-curve-points", type=int, default=40, help="Maximum representative points per curve.")
    args = parser.parse_args()

    source_csv = args.csv.expanduser().resolve()
    if not source_csv.exists():
        raise FileNotFoundError(source_csv)
    output_dir = args.out
    if output_dir is None:
        output_dir = Path.cwd() / "outputs" / "game_round_player_analysis" / clean_name(source_csv.stem)
    result = analyze(source_csv, output_dir.expanduser().resolve(), args.max_curve_points)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
