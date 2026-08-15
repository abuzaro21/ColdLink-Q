# Phase 4 Waveform Router Conflict Demo

This validates finite 4 K waveform-router resources and reports schedule conflicts.

Every number below is produced by this run. `legacy` is the same model with the
three checks added in this revision switched off (`legacy_router_config`), so the
before/after column is measured in-process rather than remembered.

| Schedule | Valid (legacy -> now) | Hard | Soft | Advisory | Distinct macros / cache |
|---|---|---|---|---|---|
| valid | True -> True | 0 -> 0 | 0 -> 0 | 0 -> 0 | 4 / 256 |
| invalid | False -> False | 7 -> 7 | 3 -> 2 | 0 -> 0 | 4 / 256 |
| cross_line_cache | True -> False | 0 -> 0 | 0 -> 1 | 0 -> 1 | 5 / 4 |

## Invalid schedule conflicts

- `same_target_overlap` (hard) on bad1, bad2: overlap on targets ['Q0']
- `frequency_guard_band` (hard) on bad1, bad2: same line drive0 (same kind), frequency spacing 5000000 Hz below guard band 20000000 Hz
- `frequency_guard_band` (hard) on bad1, bad3: same line drive0 (same kind), frequency spacing 10000000 Hz below guard band 20000000 Hz
- `crosstalk_threshold` (soft) on bad1, bad3: estimated score 0.031360 above threshold 0.02
- `frequency_guard_band` (hard) on bad2, bad3: same line drive0 (same kind), frequency spacing 5000000 Hz below guard band 20000000 Hz
- `crosstalk_threshold` (soft) on bad2, bad3: estimated score 0.036894 above threshold 0.02
- `waveform_generator_capacity` (hard) on bad1, bad2, bad3: 3 active drive ops at tick 115, capacity 2
- `waveform_generator_capacity` (hard) on bad1, bad2, bad3, bad4: 4 active drive ops at tick 120, capacity 2
- `waveform_generator_capacity` (hard) on bad2, bad3, bad4: 3 active drive ops at tick 164, capacity 2

## Cross-line / macro-cache schedule conflicts

The legacy model reports this schedule as completely clean. It is not.

- `cross_line_frequency_proximity` (soft) on x1, x2: lines drive0/drive1, frequency spacing 2000000 Hz below cross-line guard band 5000000 Hz (weaker than a same-line collision: attenuated by unmeasured line-to-line isolation)
- `macro_cache_overflow` (advisory) on x1, x2, x3, x4, x5: 5 distinct macros required, cache holds 4; at least 1 macro(s) must be re-loaded over the link mid-schedule

## Claim boundary

The model checks schedule/resource/crosstalk constraints only. It does not claim physical pulse fidelity.
The crosstalk score is a screening heuristic: it ignores package modes, line impedance,
and all measured calibration data. The guard bands, the crosstalk detuning linewidth,
and the macro-cache capacity are assumptions with no measured source.

`advisory` conflicts do not invalidate a schedule. A macro-cache overflow is executable;
it costs downlink bandwidth for mid-schedule re-loads, and `cache_overflow_count` is a
lower bound on those re-loads because this is a distinct-macro count, not an LRU model.