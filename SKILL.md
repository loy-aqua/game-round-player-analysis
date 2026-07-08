---
name: game-round-player-analysis
description: Lightweight local analysis for one-player casino/game round CSV exports, especially slots and wheel payout games with Chinese columns such as 日期, 下注额度, 玩家剩余金币, 系统盈利金额, RTP/返奖率, 是否调控, 黑名单, 系统轮数, and multiplier bet-area columns. Use when Codex is asked to analyze a player's profit curve, RTP curve, hit/result contribution, stake/segment performance, balance jumps, or to create a compact report from per-round game CSV data without loading large raw files into model context.
---

# Game Round Player Analysis

## Principle

Keep computation local and context small. Do not paste or summarize large CSV rows in chat. Run the bundled script first, then read only `analysis_summary.json` and `report.md`; use `artifact_payload.json` only when rendering a Data Analytics report.

## Quick Workflow

1. Resolve the skill directory from this `SKILL.md`, then run the script against the CSV:

```bash
SKILL_DIR=/path/to/game-round-player-analysis
python3 "$SKILL_DIR/scripts/analyze_round_csv.py" /path/to/round.csv --out /path/to/output_dir
```

Prefer the current Codex bundled Python when available, otherwise use any Python with `pandas` installed:

```bash
python3 "$SKILL_DIR/scripts/analyze_round_csv.py" /path/to/round.csv --out /path/to/output_dir
```

2. Inspect the generated small files:

- `analysis_summary.json`: exact numeric KPIs and caveats.
- `report.md`: concise Chinese narrative summary.
- `derived_rounds.csv`: full normalized per-round details for drilldown.
- `artifact_payload.json`: compact `manifest` + `snapshot` payload for Data Analytics rendering.

3. If the user wants charts/report cards, validate then render `artifact_payload.json` with Data Analytics tools. Do not use render as a validator.

4. In the final answer, report the key KPIs, mention whether the artifact rendered, and link the generated files.

## Supported Inputs

The script auto-detects:

- Slots-style exports with `日期`, `下注额度`, `玩家剩余金币`, `系统盈利金额`, `RTP`, `是否调控`.
- Wheel payout exports with `日期`, `系统轮数`, `下注额度`, multiplier bet areas like `5倍`, `45倍`, `25倍`, `15倍`, `10倍`, `玩家剩余金币`, `系统盈利金额`, `返奖率`, `黑名单`.
- Generic round exports if they include at least `下注额度` and `系统盈利金额`.

For the detailed metric contract, read `references/metrics.md` only when you need to explain formulas or check assumptions.

## Output Interpretation

- `player_net = -系统盈利金额`.
- `payout = 下注额度 - 系统盈利金额`.
- `observed_rtp = sum(payout) / sum(下注额度)`.
- `external_delta = current_balance - previous_balance - current_player_net`; treat it as account-flow noise, not game settlement.
- For wheel games, `driver` is inferred by checking whether `payout = bet_area * displayed_multiplier`. Unmatched or ambiguous rows are labeled instead of forced.

## Low-Context Rules

- Do not `cat` a large CSV into context. Use `head`, `wc`, and the script output.
- Keep chart payloads bounded. The script already downsamples curves while retaining endpoints and extreme win/loss rounds.
- Render compact artifacts first; keep full rows in `derived_rounds.csv`.
- Do not infer theoretical RTP or control causality from one player. Frame results as observed sample behavior unless additional math/config/log evidence is provided.
