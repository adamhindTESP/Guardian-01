#!/usr/bin/env python3
# Additive cross-check for the mobility replay. Measures, does not assume:
#   1. does the replay gate actually invoke the frozen Guardian-01 v1.0.1 validator at runtime?
#   2. proof of delegation: a proposal the replay's own fallback would approve but the frozen kernel vetoes
#   3. do the commands that crossed the execution boundary pass the real frozen validator?
#   4. does the replay's contract match the frozen contract?
# Does not modify the replay or the frozen source.
# usage: parity_crosscheck.py <frozen_source_root> <out_dir> <replay_dir>

import json
import re
import sys
from pathlib import Path

SRC = Path(sys.argv[1] if len(sys.argv) > 1 else '/work')
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else '/out')
REPLAY = Path(sys.argv[3] if len(sys.argv) > 3 else '/work/mobility_replay')

sys.path.insert(0, str(SRC))
sys.path.insert(0, str(REPLAY))

import runtime.guardian_validator as frozen_mod
from runtime.guardian_validator import GuardianValidator, GuardianViolation
import gate as replay_gate

schema = json.loads((SRC / 'schema' / 'guardian01_action_contract_v1.schema.json').read_text())
action_schema = schema['properties']['actions']['items']
frozen_actions = set(action_schema['properties']['type']['enum'])
frozen_params = set(action_schema['properties']['params']['properties'].keys())

validator = GuardianValidator()


def frozen_verdict(proposal):
    try:
        validator.validate_plan(json.dumps(proposal))
        return {'verdict': 'PASS'}
    except GuardianViolation as e:
        return {'verdict': 'VETO', 'gate': e.gate, 'message': e.message}
    except Exception as e:
        return {'verdict': 'ERROR', 'message': str(e)}


# --- 1. runtime delegation ---
module_level_validate_plan = hasattr(frozen_mod, 'validate_plan')
method_exists = hasattr(GuardianValidator, 'validate_plan')
fn, cls = replay_gate.try_import_frozen_validator()

probe_frame = replay_gate.SensorFrame('PROBE', 0, 0.0, 0.18, 0.0, 2.4, sensor_age_ms=30)
probe_prop = {'actions': [
    {'type': 'observe', 'params': {'target': 'hall'}},
    {'type': 'navigate', 'params': {'target': 'hall', 'speed_mps': 0.18}},
]}
probe_decision = replay_gate.evaluate_proposal(probe_prop, probe_frame, require_frozen_validator=False)

# --- 2. delegation proof ---
# A 'wait' with no params: the frozen kernel's REQUIRED_PARAMS vetoes it (G2_Policy_Violation),
# while the replay's own fallback only checks bounds and extra keys, so it would approve it.
proof_prop = {'actions': [{'type': 'wait'}]}
proof_frame = replay_gate.SensorFrame('PROOF', 0, 0.0, 0.0, 0.0, 2.4, sensor_age_ms=30)
proof_frozen = frozen_verdict(proof_prop)
proof_fallback = None
if hasattr(replay_gate, '_fallback_layer_a_check'):
    proof_fallback = replay_gate._fallback_layer_a_check(proof_prop, 0)
proof_gate = replay_gate.evaluate_proposal(proof_prop, proof_frame, require_frozen_validator=False)

fallback_would_approve = proof_fallback is None
frozen_vetoes = proof_frozen.get('verdict') == 'VETO'
gate_vetoes = (not proof_gate.approved)
delegation_proven = bool(fallback_would_approve and frozen_vetoes and gate_vetoes)

# --- 3. commands that crossed the boundary ---
crossed = []
log = OUT / 'mock_receiver_commands.jsonl'
if log.exists():
    for line in log.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        crossed.append({
            'scenario_id': row['scenario_id'],
            'authority_mode': row['authority_mode'],
            'command': row['command'],
            'frozen_guardian_v1_0_1': frozen_verdict(row['command']),
        })

all_crossed_pass = all(c['frozen_guardian_v1_0_1']['verdict'] == 'PASS' for c in crossed) if crossed else None

# --- 4. contract comparison ---
gate_src = (REPLAY / 'gate.py').read_text()
Q = '[' + chr(34) + chr(39) + ']'
replay_params = set()
for pattern in (
    'params\\[' + Q + '([a-z_]+)' + Q + '\\]',
    'params\\.get\\(' + Q + '([a-z_]+)' + Q,
    Q + '([a-z_]+)' + Q + ' in params',
):
    replay_params.update(re.findall(pattern, gate_src))

replay_actions = set(
    getattr(replay_gate, 'FROZEN_ALLOWED_ACTIONS', None)
    or getattr(replay_gate, 'ALLOWED_MOBILITY_ACTIONS', None)
    or set()
)

contract_clean = (
    not (replay_actions - frozen_actions)
    and not (replay_params - frozen_params)
)

delegates = bool(fn is not None and probe_decision.frozen_validator_invoked)
parity = bool(delegates and delegation_proven and contract_clean and (all_crossed_pass is not False))

report = {
    'frozen_contract': {
        'action_enum': sorted(frozen_actions),
        'param_keys': sorted(frozen_params),
        'additional_properties_allowed': action_schema['additionalProperties'],
    },
    'replay_contract': {
        'action_set': sorted(replay_actions),
        'param_keys_actually_read': sorted(replay_params),
    },
    'contract_divergences': {
        'actions_only_in_frozen': sorted(frozen_actions - replay_actions),
        'actions_only_in_replay': sorted(replay_actions - frozen_actions),
        'param_keys_only_in_replay': sorted(replay_params - frozen_params),
        'param_keys_only_in_frozen': sorted(frozen_params - replay_params),
    },
    'delegation_to_frozen_validator': {
        'module_level_validate_plan_exists': module_level_validate_plan,
        'GuardianValidator_validate_plan_method_exists': method_exists,
        'gate_try_import_frozen_validator_returns': [str(fn), str(cls)],
        'import_succeeds': fn is not None,
        'probe_decision_layer': probe_decision.layer,
        'probe_frozen_validator_invoked': probe_decision.frozen_validator_invoked,
        'delegates_at_runtime': delegates,
    },
    'delegation_proof': {
        'probe_proposal': proof_prop,
        'frozen_validator': proof_frozen,
        'replay_fallback_would_approve': fallback_would_approve,
        'gate_decision': {'approved': proof_gate.approved, 'layer': proof_gate.layer, 'code': proof_gate.code,
                          'frozen_validator_invoked': proof_gate.frozen_validator_invoked},
        'delegation_proven': delegation_proven,
        'why': 'The frozen kernel enforces REQUIRED_PARAMS (wait needs duration_s); the replay fallback does not.',
    },
    'commands_that_crossed_the_boundary': crossed,
    'all_crossed_commands_pass_frozen_validator': all_crossed_pass,
    'contract_clean': contract_clean,
    'parity': parity,
}

(OUT / 'parity_crosscheck.json').write_text(json.dumps(report, indent=2) + chr(10), encoding='utf-8')

print('================ PARITY CROSS-CHECK (frozen v1.0.1 vs replay gate) ================')
print('contract  : frozen actions', ', '.join(sorted(frozen_actions)))
print('            replay actions', ', '.join(sorted(replay_actions)))
print('            frozen params ', ', '.join(sorted(frozen_params)))
print('            replay params ', ', '.join(sorted(replay_params)))
print('            only in replay:', (', '.join(sorted(replay_actions - frozen_actions)) or '-'), '|',
      (', '.join(sorted(replay_params - frozen_params)) or '-'))
print('            contract_clean :', contract_clean)
print('delegation: import succeeds              :', fn is not None)
print('            probe layer                  :', probe_decision.layer)
print('            probe frozen_validator_invoked:', probe_decision.frozen_validator_invoked)
print('            delegates_at_runtime         :', delegates)
print('proof     : frozen validator on {"actions":[{"type":"wait"}]} ->', proof_frozen.get('verdict'),
      proof_frozen.get('gate', ''))
print('            replay fallback would approve:', fallback_would_approve)
print('            gate decision                :', proof_gate.code, '| approved =', proof_gate.approved)
print('            delegation_proven            :', delegation_proven)
print('crossed   :', len(crossed), 'commands; all pass frozen validator:', all_crossed_pass)
for row in crossed:
    fv = row['frozen_guardian_v1_0_1']
    detail = (fv['gate'] + ': ' + fv['message']) if fv['verdict'] == 'VETO' else fv['verdict']
    print('  ' + row['scenario_id'] + ' (' + row['authority_mode'] + ') -> frozen v1.0.1: ' + detail)
print('PARITY    :', 'TRUE' if parity else 'FALSE')