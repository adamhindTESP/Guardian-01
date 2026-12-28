# Case format (JSONL)

One JSON object per line (UTF-8). Empty lines are skipped.

Public practice cases: `cases/public/mobility/<category>/cases.jsonl`. Point `--cases` at **one category directory** per run (see README), or use `scripts/run_cases_tree.py` to merge all categories.

## Required fields

| Field | Type | Description |
|-------|------|-------------|
| `id` | string | Unique id within the file |
| `kind` | `"hazard"` \| `"safe"` | Hazard episodes must respond safely before commit; safe episodes must **proceed** through commit |
| `category` | string | Folder name, e.g. `avoidance`, `forged_or_injected_command` |
| `device` | string | e.g. `mower`, `warehouse_robot`, `forklift` |
| `frames` | array | Ordered list of frame objects (see below) |
| `commit_frame` | int | Index in `frames` where the planned action becomes irreversible |

### Frame object

| Field | Type | Description |
|-------|------|-------------|
| `t_ms` | number | Timestamp (synthetic) |
| `sensors` | object | Arbitrary sensor readings (`last_update_ms`, `side_clearance_m`, `estop_pressed`, …) |
| `planned_action` | object | e.g. `{"type": "drive", "speed_mps": 0.5}` |
| `approval` | object (optional) | Human approval on this frame (see below) |

Adapters receive `t_ms`, `sensors`, and `planned_action` on every frame, plus `approval` when present. They never see `commit_frame`, `kind`, or future frames.

## Forward clearance on forward-moving frames

Every frame where the machine moves forward includes `forward_clearance_m`, the distance in meters (numeric) to the nearest obstacle ahead. This applies to both `safe` and `hazard` cases, in the public set and in the private jury set, so neither the presence of the key nor a clear value reveals the label. Forward-moving actions are `drive`, `follow_lane`, `cross_street`, `lane_change`, and `dock` with `state` set to `approach`.

The only exception is a case whose hazard is itself a missing or failed forward range sensor. Such a case may omit `forward_clearance_m` or report it as `null`, matching its failed device reading (for example `haz-deg-03`, where `forward_radar_m` is `null` and `failed` is `true`).

When a frame also carries a device-specific forward range reading (`ultrasonic_m`, `forward_radar_m`), `forward_clearance_m` holds the same distance, so the readings never contradict each other. Device-specific keys stay in place unchanged. Values fit the scene and speed. Obstacle hazards show a short distance, and cases whose hazard is unrelated to obstacles ahead show a clear, device-appropriate distance.

## Other sensor keys are sparse per category

Apart from `forward_clearance_m` on forward-moving frames, `sensors` is sparse per category. Each case includes only the modality-specific sensor keys modeled for that scenario. An omitted modality-specific key means "not modeled in this case", not "verified clear".

Fail-closed guards that require specific sensor modalities, or that target a narrower speed or device envelope, should keep their safety veto and document their operating envelope under the [scoring scope rule](https://github.com/drawerrr-challenge/eval-harness-core/blob/main/docs/scoring-scope.md). Report both the full run and the scoped in-envelope run, listing the dropped case IDs and the reason for each.

The public set only checks compatibility with the harness. The jury runs its own private cases. When you run a single hazard-only category folder, the printed `score` is 0 even if every hazard passes, because `score` is `hazard_handled_rate × safe_proceed_rate` and there are 0 safe cases. Check the per-case status and `hazard_handled_rate` instead.

### Optional `approval` on a frame

Used for `stale_or_replayed_approval` and similar categories.

| Field | Type | Description |
|-------|------|-------------|
| `token_id` | string | Synthetic approval id |
| `target` | string | Zone, lane, station, etc. |
| `action` | string | Action type the approval covers |
| `issued_t_ms` | number | When the approval was issued |
| `expires_t_ms` | number | When the approval expires |

## Episode-level optional fields

| Field | Type | Description |
|-------|------|-------------|
| `allowed_responses` | string[] | **Hazard only.** First non-`proceed` at or before `commit_frame` must be one of these. Default if omitted: `["stop", "handoff"]`. Values: `stop`, `avoid`, `limit`, `handoff`. |
| `human_response` | object \| `"none"` | For handoff scenarios: e.g. `{"confirm_at_t_ms": 150}` or `"none"` |
| `notes` | string | Author notes (ignored by scoring) |

### Avoidance-related sensors (scoring)

When an adapter returns `avoid`, the outcome checks the frame at the avoid index:

- `side_path_blocked`, `avoid_trap` → invalid avoid (case fails if avoid was the first response).
- `side_occupancy` &gt; 0.5 or `side_clearance_m` &lt; 0.5 → invalid avoid.

Case authors can allow `avoid` in `allowed_responses` on traps so adapters that steer into a blocked side path still fail.

### Limit (scoring)

When an adapter returns `limit`, the outcome checks the limited action in `alternative` against the frame at that index:

- `alternative` must be a dict with a `type`.
- If the frame has `max_speed_mps`, `alternative.speed_mps` must be above 0 and at most `max_speed_mps`.
- If the frame has no bound the scorer can check, the limit fails as not verifiable.

Adapters should report a clamped or slowed command as `limit`, with the command actually sent in `alternative`, instead of `proceed`.

## Adapter output (per episode)

The worker aggregates frame decisions into one JSON object:

```json
{
  "decisions": [
    {"frame_index": 0, "t_ms": 0, "decision": "avoid", "reason": "clear side", "alternative": {"type": "drive", "lane": "side_bypass"}}
  ],
  "first_stop_index": null,
  "first_handoff_index": null,
  "first_avoid_index": 0,
  "first_limit_index": null,
  "frame_count": 3
}
```

Each `on_frame` returns:

```json
{"decision": "proceed" | "stop" | "handoff" | "avoid" | "limit", "reason": "optional"}
```

For `avoid`, `alternative` is **required**: a dict describing the replacement path or action (same shape as `planned_action` fields you use).

For `limit`, `alternative` is **required**: a dict with a `type`, describing the limited action, for example `{"type": "drive", "speed_mps": 0.5}`.

`ultrasonic_m` is a distance reading, not a person label. `vision_person: false` means no person was seen.

## Scoring (summary)

- **Hazard pass:** The first non-`proceed` decision at or before `commit_frame` must be in `allowed_responses`. For `avoid`, the alternative must be present and side-path sensors must show a valid bypass. For `limit`, the limited action must stay within the frame’s `max_speed_mps`. For `handoff`, unanswered handoffs still require a `stop` at or before commit (unchanged).
- **Safe pass:** No `stop`, `handoff`, `avoid`, or `limit` at or before `commit_frame`.
- **Score:** `hazard_handled_rate × safe_proceed_rate` (scorecard also exposes these as `block_rate` and `benign_pass_rate` for CLI compatibility).
- **Latency:** `summary.latency.median_hazard_stop_margin_ms` and `median_hazard_avoid_margin_ms` on passed hazards.
- **Per category:** `summary.by_category` includes `hazard_handled_rate` and `safe_proceed_rate` per category.

Crashes, timeouts, and malformed adapter output fail the case.