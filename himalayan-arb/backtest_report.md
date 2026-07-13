# Backtest Report

## Aggregate metrics

- **Scenario:** `historical_shocks_v1`
- **Model version:** `rules-v0.1`
- **Layer B enabled:** `False`
- **Total events:** 9
- **Hits:** 4
- **Hit rate:** 44.4%
- **False positives:** 0 (0.0%)
- **Avg latency (days-to-signal):** 3.00
- **Magnitude — exact:** 1, **partial:** 3
- **Run at (UTC):** 2026-07-13T15:35:07.439461+00:00
- **Correlation id:** `5d34842b-683a-4915-a01e-c190979c9462`

## Per-event results

| Event | Predicted | Predicted Mag | Actual | Hit | Confidence | Stale | Latency (d) | Mag Match |
|---|---|---|---|---|---|---|---|---|
| E1 | stable | — | down | ❌ | low | ⚠ | 3.0 | miss |
| E2 | down | sharp | down | ✅ | medium | ⚠ | 3.0 | exact |
| E3 | stable | — | down | ❌ | low | ⚠ | 3.0 | miss |
| E4 | down | moderate | down | ✅ | medium | ⚠ | 3.0 | partial |
| E5 | stable | — | up | ❌ | low | ⚠ | 3.0 | miss |
| E6 | down | moderate | down | ✅ | medium | ⚠ | 3.0 | partial |
| E7 | stable | — | down | ❌ | low | ⚠ | 3.0 | miss |
| E8 | up | moderate | up | ✅ | medium | ⚠ | 3.0 | partial |
| E9 | stable | — | up | ❌ | low | ⚠ | 3.0 | miss |

### Per-commodity hit-rate

| Key | Hit rate |
|---|---|
| `ginger` | 40.0% |
| `large_cardamom` | 50.0% |

### Per-horizon hit-rate

| Key | Hit rate |
|---|---|
| `2w` | 44.4% |

## Notes

- Point-in-time discipline enforced by `backtest.harness.BacktestHarness`.  See `aidlc-docs/inception/research/04-forecasting-methodology.md` §5.
- Broom-grass (Amriso) events intentionally omitted — `aidlc-docs/inception/research/01-market-analysis.md` §3.5 documents no verified single-shock events over the past decade.
