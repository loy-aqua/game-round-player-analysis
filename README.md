# Game Round Player Analysis

Lightweight Codex skill and CLI utility for analyzing one-player casino/game round CSV exports without loading large raw datasets into the model context.

It is designed for player-level slots and wheel payout investigations where you need profit curves, observed RTP curves, hit/result contribution, stake or date segmentation, and balance reconciliation checks.

## What It Does

- Detects slots-style, wheel-style, and generic round CSVs.
- Computes player net, payout, observed RTP, cumulative RTP, rolling RTP, largest win/loss rounds, drawdown, zero-return rate, and balance jumps.
- Infers wheel result groups such as `未派奖`, `5倍`, `25倍`, `45倍`, `未匹配`, and `多倍率可匹配`.
- Writes compact outputs so Codex can summarize or render charts without ingesting the full CSV.

## Install As A Codex Skill

Clone this repository into your Codex skills directory:

```bash
mkdir -p ~/.codex/skills
git clone https://github.com/loy-aqua/game-round-player-analysis.git ~/.codex/skills/game-round-player-analysis
```

Then invoke it in Codex with:

```text
Use $game-round-player-analysis to analyze /path/to/round.csv
```

## CLI Usage

Install Python dependencies:

```bash
python3 -m pip install -r requirements.txt
```

Run the analyzer:

```bash
python3 scripts/analyze_round_csv.py examples/wheel_sample.csv --out outputs/wheel_sample
python3 scripts/analyze_round_csv.py examples/slots_sample.csv --out outputs/slots_sample
```

Generated files:

- `analysis_summary.json`: exact KPIs and caveats.
- `report.md`: concise Chinese narrative summary.
- `derived_rounds.csv`: normalized per-round drilldown data.
- `artifact_payload.json`: compact Data Analytics report payload with `manifest` and `snapshot`.

## Supported CSV Shapes

Slots-style exports:

- `日期`
- `下注额度`
- `玩家剩余金币`
- `系统盈利金额`
- `RTP`
- `是否调控`

Wheel-style exports:

- `日期`
- `系统轮数`
- `下注额度`
- multiplier bet areas such as `5倍`, `45倍`, `25倍`, `15倍`, `10倍`
- `玩家剩余金币`
- `系统盈利金额`
- `返奖率`
- optional `黑名单`, `白名单`

Generic exports are supported when they include at least `下注额度` and `系统盈利金额`.

## Metric Contract

Core formulas:

- `payout = 下注额度 - 系统盈利金额`
- `player_net = -系统盈利金额`
- `observed_rtp = sum(payout) / sum(下注额度)`
- `external_delta = current_balance - previous_balance - current_player_net`

See [references/metrics.md](references/metrics.md) for the detailed contract.

## Privacy

Do not commit real player exports, generated outputs, or account-level data. The repository includes only synthetic examples.

## License

MIT
