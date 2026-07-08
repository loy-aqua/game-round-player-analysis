# Metric Contract

Use this reference only when formulas or assumptions need to be explained.

## Core Fields

- `bet`: `下注额度`.
- `system_profit`: `系统盈利金额`.
- `payout`: `bet - system_profit`.
- `player_net`: `-system_profit`.
- `single_round_rtp`: `payout / bet`.
- `observed_rtp`: `sum(payout) / sum(bet)`.
- `cum_player_net`: cumulative `player_net` in chronological order.
- `cum_rtp`: cumulative `sum(payout) / sum(bet)`.
- `external_delta`: `current_balance - previous_balance - current_player_net`.

## Sorting

- Slots-style CSVs usually contain full timestamps in `日期`; sort by parsed datetime.
- Wheel-style CSVs may contain date only; sort by `日期` then `系统轮数`.
- Preserve original row order only as a tie breaker.

## Driver Fields

- For wheel games, infer `driver` by matching `payout = bet_area * multiplier`.
- Keep `未派奖`, `未匹配`, and `多倍率可匹配` as explicit categories.
- For slots/generic games, use bet quantile buckets as a compact stake-driver view.

## Caveats

- A high observed RTP in one player sample is not theoretical RTP.
- Balance jumps are not automatically game win/loss. They may be recharge, withdrawal, cross-game transfer, account correction, or export timing.
- Control flags such as `是否调控` or `黑名单` are descriptive without strategy logs and matched control samples.
