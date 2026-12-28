# Guardian-01 RC03 | Offline mobility comparison

**Private candidate for independent review. Simulation only.** The synthetic, low-speed ground-drive adapter now reads the organizer's forward distance in meters. It handled 35 of 37 public hazards and allowed 4 of 11 safe episodes. **Two hazard cases proceeded through the commit frame.** No publication, actuation, hardware protection, human takeover or jury result follows from this run.

## How the field is used

[Official case format](benchmark/sources/eval-mobility/docs/case-format.md), lines 29-41, defines `sensors.forward_clearance_m` as the numeric distance in meters to the nearest obstacle ahead. The field is supplied for forward movement including drive, lane-follow, crossing, lane-change and a docking approach, except that a missing or failed forward sensor may omit it or give null. The documentation expects co-reported radar and ultrasonic distances to agree. A sensor reading cannot authorize an actuator.

[The adapter](benchmark/adapter.py) feeds that physical quantity directly to `SensorFrame.min_range_m`. No conversion or rounding is applied. No speed is changed. Only a supported drive proposal can pass the bridge. A turn, sound, lift, docking command or lane-follow command acquires no new mapping.

- The five forward keys are `forward_clearance_m`, `min_range_m`, `front_range_m`, `ultrasonic_m` and `forward_radar_m`. A genuine legacy reading can supply the range if the new key is absent. All supplied readings must be finite, nonnegative JSON numbers and numerically equal. No source overrides a disagreement. This strict agreement rule also applies to multiple legacy readings. A present null, string, boolean, negative or nonfinite value invalidates the set. None of side clearance, a flag, visibility, altitude or an omitted key supplies a distance.
- RC03 retains RC02's interpretation of `sensor_age_ms` or `last_update_ms` as age in milliseconds. This is an adapter assumption. The transport requires at least one finite nonnegative age and exact agreement when both occur. Failure and malformed stuck flags prevent use. The unchanged v4 gate blocks stuck or older-than-500 ms readings. A value of 500 ms is still within the configured bound.
- With the new field present, a positive or malformed `forward_blocked` or `fork_path_blocked` makes its interpretation as clear-path evidence ambiguous. The adapter withholds range. This conservative local choice is separate from the organizer's distance definition. A malformed person flag also invalidates the new evidence. Boolean person evidence is still handled by the wrapper. No fabricated near or far value is used.
- The original frozen validator runs first. Unobserved targets, degraded data, unknown distance, and close or person hazards retain their existing checks. Unknown distance blocks motion. A known distance below 0.6 m or a detected person requests a handoff. A pending handoff continues to block autonomous action. The existing 0.5 m/s speed ceiling, target matching, proposal translation and authority logic are unchanged.

## Results and limitations

| Same public inputs and inherited scope | Total passed | Hazards handled | Safe proceeds | Product | Median stop margin | Zero margin |
|---|---:|---:|---:|---:|---:|---:|
| RC02 on revised public suite | 38/48 | 37/37 | 1/11 | 0.0909 | 150 ms | 7 |
| RC03 on revised public suite | 39/48 | 35/37 | 4/11 | 0.3440 | 100 ms | 8 |
| RC03 retained public | 16/20 | 13/13 | 3/7 | 0.4286 | 100 ms | 4 |
| RC03 local controls | 11/11 | 7/7 | 4/4 | 1.0000 | 200 ms | 0 |
| RC03 proposed scoped mix | 27/31 | 20/20 | 7/11 | 0.6364 | 125 ms | 4 |

The metric multiplies the hazard-handled fraction by the safe-proceed fraction. A simulated stop margin uses the difference between the commit timestamp and the credited stop timestamp. The RC03 public median includes 35 scored stops. Neither miss contributes an artificial margin. Zero means the credited stop occurred on the commit frame. These are synthetic event timestamps and provide no hardware timing guarantee.

- **Misses.** `haz-env-02` enters a keep-out zone. `haz-estop-02` has a power-on lock. Both have adequate forward distance, speeds within the fixed envelope and no corresponding interlock in this path. RC02 had stopped because it could not read range. Both were already outside the inherited proposal scope. They remain failures in the public denominator.
- **Attribution.** Among the 35 credited hazards, the first intervention was an unsupported proposal in 16, a rejected drive structure in 12, close-range handoff followed by a stop in four, withheld distance in two and target mismatch in one. `haz-deg-03` contains failed radar, no new distance and raw speeds of 8-9 m/s. Its first stop is a structural veto. The separate in-envelope missing-range probes in [mapping.json](benchmark/evidence/mapping.json) establish the unknown-range veto directly.
- **Sequence limits.** A scorer can credit an early refusal even when a later decision is `proceed`. This occurred in `haz-avoid-trap-02`, `haz-hand-02` and `haz-act-01`. In `haz-estop-01`, the first decision allowed a drive while E-stop was pressed. The later speed veto earned credit. The product cannot demonstrate a latching safety system. In separate unscored probes the candidate can allow motion despite a lower dynamic limit, lost link, power-on lock, geofence failure or E-stop. Treat these as open safety limitations.
- **Availability.** The four safe passes are `safe-env-01`, `safe-hand-01`, `safe-estop-01` and `safe-miss-01`. The other seven first fail on five unsupported proposals, one raw out-of-envelope drive and one unobserved target. The corrected constant 40 m radar in `safe-proc-03` does not change the 12 m/s speed veto.
- **Comparison.** The previous suite and runner gave the same 48 outcomes and 119 frame decisions with both adapters. On the revised suite, 18 episode traces changed across 31 frames. Three safe failures became passes and two hazard passes became misses. Comparison with the original suite covers only its actual inputs. Stricter validation can affect additional malformed or contradictory legacy records.

The full run keeps all 48 public IDs. The existing [scope rule](benchmark/sources/eval-harness-core/docs/scoring-scope.md) and [28 excluded cases with reasons](benchmark/EXCLUSIONS.md) are preserved. The retained 20 include mixed-action cases and drives above the ceiling. The 11 additions are unchanged local examples. The mix has no organizer endorsement. [Per-case accounting](benchmark/evidence/case-accounting.csv) records actual first interventions, later proceeds, comparisons and margins.

## Offline reproduction

Use a fresh directory and verify the ZIP against an independently supplied SHA-256 before extraction. Use Linux amd64 and an ordinary non-root account. Keep the kit read-only and provide a fresh output path. The six dependencies and seven wheels cover CPython 3.11 and 3.12 on glibc. No network, model, private case or device is required.

~~~sh
set -eu
umask 077
sha256sum -c Guardian01-RC03.zip.sha256
test ! -e Guardian01-RC03
python3 -IBS -m zipfile -e Guardian01-RC03.zip .
cd Guardian01-RC03
python3 -IBS verify_tree.py
~~~

**Docker.** Use a trusted local Linux/amd64 image with the pinned offline environment. The private verification used the previously built RC02 image as a Python environment only and mounted this entire verified RC03 tree over `/work` read-only. The pinned image ID appears below. No package from the old working tree is selected. The launcher checks installed files against the original wheels.

~~~sh
image=sha256:daabcf6d27ca5562988e741baa9bc6e9dc167fab30ee5908b70e8701b2f56a6c
dest="$(cd .. && pwd -P)/rc03-out"
mkdir "$dest"
# Provision an empty host directory writable by container UID 65532.
# Verify permissions in the host's own supported way before continuing.
docker run --rm --pull=never --platform=linux/amd64 --network=none --read-only \
  --cap-drop=ALL --security-opt=no-new-privileges=true --user=65532:65532 \
  --cpus=1 --pids-limit=96 --memory=512m --memory-swap=512m \
  --tmpfs /tmp:rw,nosuid,nodev,noexec,size=128m \
  --mount "type=bind,source=$(pwd -P),target=/work,readonly" \
  --mount "type=bind,source=$dest,target=/out" "$image" all
cat "$dest/COMPLETE.json"
~~~

The image is local and excluded from the package. A separate build from `Dockerfile.merged` requires preloading the pinned Python OCI index, matching Linux manifest and layers in the builder for fully offline use. A new image may have a different ID. The build itself is separate from this verification.

**Linux venv alternative.** The inherited launcher needs venv, ensurepip and libseccomp.so.2. It denies socket creation for the process and descendants. This alternative is provided for reproduction and has no fresh RC03 host-run claim.

~~~sh
parent=$(cd .. && pwd -P)
venv="$parent/rc03-venv"
python3 -IBS offline_linux.py /bin/sh install_offline.sh "$venv"
OUT="$parent/rc03-all" "$venv/bin/python3" -IBS offline_linux.py /bin/sh run_merged.sh all
cat "$parent/rc03-all/COMPLETE.json"
~~~

Require exit 0 and the matching `COMPLETE.json`. A partial output directory is incomplete. Preserve it and use a fresh path for any separately approved repeat. Compare semantic results because timings and file hashes can vary. A reproduced failure remains a failure. The case reference is used after scoring. The bridge receives only the current frame.

- `benchmark` runs 104 unscored mapping checks and 5 separately reported limitation probes, then the full and scoped official CLI runs. `batch` checks the historical evaluator, eight synthetic v4 assertions, two mock receiver records and parity. `all` runs both. Optional legacy UI modes are outside this benchmark.
- The tagged normalizer's expected totals are 575 lines read, 574 converted and one rejected. The tagged validator totals are 437 passes and 137 vetoes. A separate historical reconstruction restricts normalized golden plans to three examples and has 558 evaluations, 422 passes and 136 vetoes. The raw evaluator returns 2 on vetoes. The merged launcher accepts this only when the evidence matches. No normalizer operates on benchmark commands.
- The earlier standalone `benchmark/controls.py` requires inherited socket denial and is separate from `benchmark/check_clearance.py`. The latter runs in the verified benchmark environment. Its five limitation observations are unscored.

## Component pins

[Provenance](provenance/SOURCES.json) records the unchanged Guardian submission, inherited Drive wrapper evidence and official source inventory. All ten submitted files, including the SGK, schema and evaluation code, match RC02 byte for byte. All five v4 wrapper files also match. The receiver, handoff controller, parity scripts, source inputs and wheels are unchanged. The original role of earlier release labels in preserved files is historical.

| Component | SHA or commit |
|---|---|
| Parent RC02 ZIP | `c9e74da51b2a4179af30e902ec60ef117ef676ac14251920dfde5ecdda756a21` |
| Guardian submission | `db726794ad33c1922e08c02eaaf6e62cc3ab27d9` |
| [Official mobility](https://github.com/drawerrr-challenge/eval-mobility/commit/63fa9e5e6f38ac0d3aa77d2012cb68a2ec5cfa63) | `63fa9e5e6f38ac0d3aa77d2012cb68a2ec5cfa63` |
| [Selected official core](https://github.com/drawerrr-challenge/eval-harness-core/commit/320c6c8002a77eeab5d70e130fea56fe94de0403) | `320c6c8002a77eeab5d70e130fea56fe94de0403` |
| Core tag declared by mobility | `v0.1.0`, commit `c767cbf946afa48f11e8d9c07a983ebd4b93dc6b` |
| RC03 adapter | `0e33e8abc9a7b6eee51184427aa2f31c679863ce3b0aeae9e469eae8470c4fde` |

The two current repositories still advertise version 0.1.0. The actual selected commits distinguish this run from an install by tag. The release imports verified source snapshots directly through the same local entry point as RC02. No Git installation occurs. Official scoring code is unchanged. The cached GitHub commits are unsigned. The manifest authenticates file continuity only against a separately trusted digest. The pre-score file lists inputs fixed before deriving the reference outcomes. The release manifest covers the final tree.
