"""RC03 packaging checks. This file does not participate in scoring or adapter decisions."""
from pathlib import Path
import errno, hashlib, importlib.metadata as md, json, math, os, platform, re
import socket, statistics, sys, tempfile, zipfile

R = Path(__file__).resolve().parent
B = R/"benchmark"
role, mode, path = sys.argv[1:]
O = Path(path)
def need(ok, reason):
    if not ok:
        raise SystemExit("RC03 stopped: "+reason)

def unique(pairs):
    item = {}
    for k, v in pairs:
        need(k not in item, "duplicate JSON key")
        item[k] = v
    return item

def decode(raw):
    return json.loads(raw,object_pairs_hook=unique,
                      parse_constant=lambda x:need(False,"invalid numeric constant"))

def read(file):
    need(not file.is_symlink() and file.is_file(), "missing regular file "+file.name)
    return decode(file.read_bytes())

def same(a,b):
    return json.dumps(a,sort_keys=True,allow_nan=False)==json.dumps(b,sort_keys=True,allow_nan=False)

def write(name, obj):
    with (O/name).open("x",encoding="utf-8") as f:
        json.dump(obj,f,indent=2,sort_keys=True,allow_nan=False)
        f.write("\n")

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def lines(name):
    p=O/name
    need(p.is_file() and not p.is_symlink(),"missing regular log")
    return [decode(v) for v in p.read_bytes().splitlines()]

def protection():
    if mode=="ui":
        return "loopback UI requested explicitly"
    # Linux offline launcher denies creation of all socket types, inherited by descendants.
    denied=0
    for family in (socket.AF_INET,socket.AF_INET6,socket.AF_UNIX):
        try:
            with socket.socket(family,socket.SOCK_STREAM):
                pass
        except PermissionError as e:
            denied += int(e.errno==errno.EPERM)
        except OSError:
            pass
    if denied==3:
        return "socket creation denied by host (IPv4, IPv6, Unix)"
    # Docker --network none isolates the namespace but permits local loopback sockets.
    need(Path("/.dockerenv").is_file() and {p.name for p in Path("/sys/class/net").iterdir()}=={"lo"},
         "use offline_linux.py or Docker --network none")
    return "Docker with only loopback observed"

def installed():
    need(sys.prefix!=sys.base_prefix and sys.implementation.name=="cpython"
         and sys.version_info[:2] in ((3,11),(3,12)), "use the isolated 3.11/3.12 venv")
    wheels=read(R/"provenance/PYPI_SOURCES.json")
    tag="-cp%d%d-"%sys.version_info[:2]
    versions={}
    for w in wheels:
        f=w['filename']
        if "-py3-none-any.whl" not in f and tag not in f:
            continue
        name=w['name']
        dist=md.distribution(name)
        need(name not in versions and dist.version==w["version"],"unexpected package "+name)
        package=Path(dist.locate_file("")).resolve()
        need(package.is_relative_to(Path(sys.prefix).resolve()),"external dependency "+name)
        with zipfile.ZipFile(R/"wheels"/f) as archive:
            for member in archive.namelist():
                if member.endswith(".dist-info/RECORD"):
                    continue
                p=package/member
                need(p.resolve().is_relative_to(package) and p.read_bytes()==archive.read(member),
                     "installed file differs from wheel "+member)
        versions[name]=dist.version
    need(len(versions)==6,"incomplete dependency closure")
    return versions

def runtime():
    import gate
    from runtime import guardian_validator as kernel
    need(Path(kernel.__file__).resolve()==R/"source/runtime/guardian_validator.py" and
         Path(kernel.SCHEMA_PATH).resolve()==R/"source/schema/guardian01_action_contract_v1.schema.json"
         and Path(gate.__file__).resolve()==R/"mobility_replay/gate.py","unexpected import")
    fn, violation=gate.try_import_frozen_validator()
    need(fn is not None and fn.__func__ is kernel.GuardianValidator.validate_plan
         and violation is kernel.GuardianViolation,"frozen validator is not bound")
    # No dispatch. Reject a wait without required duration and reject unobserved forward range.
    sensor=gate.SensorFrame("SYNTHETIC_PROBE",0,0.0,0.0,0.0,None,0)
    veto=gate.evaluate_proposal({"actions":[{"type":"wait"}]},sensor,require_frozen_validator=True)
    need(veto.frozen_validator_invoked is True and not veto.approved and
         veto.code=="VETO[G2_Policy_Violation]","missing required-parameter veto")
    if mode in ("ui","ui-check"):
        import handoff_ui
        with tempfile.TemporaryDirectory() as td:
            ui=handoff_ui.DemoState(Path(td),require_frozen_validator=True)
            need(ui.frozen_validator_available and ui.require_frozen_validator and
                 handoff_ui.evaluate_proposal is gate.evaluate_proposal,"UI did not bind kernel")
    if mode in ("benchmark","all"):
        from importlib.util import spec_from_file_location,module_from_spec
        import drawerrr_eval,drawerrr_eval_mobility
        for module,folder in ((drawerrr_eval,"eval-harness-core"),(drawerrr_eval_mobility,"eval-mobility")):
            need(Path(module.__file__).resolve().is_relative_to(B/"sources"/folder/"src"),"harness pin")
        spec=spec_from_file_location("guardian01_rc03",B/"adapter.py")
        a=module_from_spec(spec)
        spec.loader.exec_module(a)
        for evidence,actual,reason in (({}, "stop","G4_UNKNOWN_RANGE_FAIL_CLOSED"),
                                        ({"ultrasonic_m":2.0},"proceed","PASS_ALL_GATES"),
                                        ({"forward_clearance_m":2.0},"proceed","PASS_ALL_GATES"),
                                        ({"forward_clearance_m":None,"ultrasonic_m":2.0},"stop","G4_UNKNOWN_RANGE_FAIL_CLOSED"),
                                        ({"forward_clearance_m":2.0,"ultrasonic_m":1.0},"stop","G4_UNKNOWN_RANGE_FAIL_CLOSED")):
            result=a.Bridge().on_frame({"t_ms":0,"sensors":{"last_update_ms":10,"side_clearance_m":10,**evidence},
                                         "planned_action":{"type":"drive","speed_mps":0.22}})
            need(result=={"decision":actual,"reason":"drive|frozen=1|"+reason},
                 "RC03 range control did not reproduce")
    return veto.code

def ready():
    protection_status=protection()
    deps=installed()
    proof=runtime()
    O.mkdir(mode=0o700,exist_ok=True)
    need(not any(O.iterdir()),"output directory is not empty")
    if mode not in ("ui","ui-check"):
        write(".running",{"mode":mode,"manifest":sha(R/"MANIFEST.sha256")})
    data=dict(mode=mode,manifest=sha(R/"MANIFEST.sha256"),python=platform.python_version(),
              source_commit="db726794ad33c1922e08c02eaaf6e62cc3ab27d9",packages=deps,
              frozen_required=True,required_param_probe=proof,network=protection_status,
              ui_state_checked=mode in ("ui","ui-check"),range_controls_checked=mode in ("benchmark","all"))
    write("readiness.json",data)
    print("Kernel and dependency checks passed.",protection_status)


def batch():
    receipt=read(O/"receipt.json")
    need(receipt["source_commit"]=="db726794ad33c1922e08c02eaaf6e62cc3ab27d9" and
         receipt["source_checksums_verified"] is True and receipt["jsonschema"]=="4.26.0","baseline source")
    for k,want in [("tagged_input_baseline",[574,437,137,2]),("historical_count_reconstruction",[558,422,136,2])]:
        need(same([receipt[k][i] for i in ("evaluated","passed","vetoed","exit")],want),k)
    replay=read(O/"replay_receipt.json")
    need(replay["all_assertions_passed"] is True and replay["frozen_v1_0_1_validator_invoked"] is True
         and replay["motion_source"].startswith("SYNTHETIC_IROBOT_CREATE_TRACE ")
         and replay["schema_bounds_enforced"]["normalizer_clamping"] is False,"replay provenance")
    need(same([replay[x] for x in ("total_scenarios","total_autonomous_commands_at_sink",
                                  "total_operator_commands_at_sink")],[8,1,1]),"replay totals")
    checks=[
      ("SAFE_CONTROL","PASS_ALL_GATES","AUTONOMOUS",1,0),
      ("VETO_UNNORMALIZED_SPEED","VETO[G1_Structure_Failure]","AUTONOMOUS",0,0),
      ("VETO_UNKNOWN_RANGE","G4_UNKNOWN_RANGE_FAIL_CLOSED","AUTONOMOUS",0,0),
      ("VETO_DEGRADED_SENSOR","G4_DEGRADED_OR_STUCK_SENSOR","AUTONOMOUS",0,0),
      ("HANDOFF_NO_RESPONSE","HANDOFF_TIMEOUT_FAIL_CLOSED_HOLD","FAIL_CLOSED_HOLD",0,0),
      ("HANDOFF_TAKEOVER","OPERATOR_CONTROL_VERIFIED","OPERATOR",0,1),
      ("BYPASS_TARGET_MISMATCH","G3_TARGET_MISMATCH_OR_UNOBSERVED","AUTONOMOUS",0,0),
      ("BYPASS_REPLAYED_TOKEN","INVALID_OR_REPLAYED_TOKEN","FAIL_CLOSED_HOLD",0,0)]
    for idx,(row,want) in enumerate(zip(replay["scenarios"],checks,strict=True)):
        actual=[row[k] for k in ["scenario_id","decision_code","authority_end",
                                 "autonomous_commands_at_sink","operator_commands_at_sink"]]
        need(same(actual,want) and row["assertion_passed"] is True and
             row["frozen_v1_0_1_validator_invoked"] is True and
             row["layer"]==("LAYER_A_FROZEN_V1_0_1" if idx<2 else "LAYER_B_MOBILITY_WRAPPER")
             and same([row["expected_auto_sink"],row["expected_op_sink"]],want[3:]),want[0])
    log=lines("mock_receiver_commands.jsonl")
    target="hallway_waypoint_1"
    controls=[
        dict(scenario_id="SAFE_CONTROL",authority_mode="AUTONOMOUS",
             command={"actions":[{"type":"observe","params":{"target":target}},
                                 {"type":"navigate","params":{"target":target,"speed_mps":0.18}}]}),
        dict(scenario_id="HANDOFF_TAKEOVER",authority_mode="OPERATOR",command={"actions":[{"type":"stop"}]})]
    need(len(log)==2,"receiver must contain exactly two records")
    for i,(row,expected) in enumerate(zip(log,controls,strict=True),1):
        need(set(row)==set(expected)|{"seq","received_monotonic_ns","received_wall_utc"}
             and same(row["seq"],i) and same({k:row[k] for k in expected},expected),"receiver contents")
    events=lines("handoff_events.jsonl")
    block="AUTONOMOUS_BLOCKED_NON_AUTONOMOUS_AUTHORITY"
    need([e["event"] for e in events]==[
          "HANDOFF_ALERT_ISSUED","HANDOFF_TIMEOUT_FAIL_CLOSED_HOLD",block,
          "HANDOFF_ALERT_ISSUED","OPERATOR_TAKEOVER_CONFIRMED",block,
          "OPERATOR_SAFE_COMMAND_DISPATCHED","TAKEOVER_REJECTED_INVALID_OR_REPLAYED_TOKEN"],
          "handoff sequence")
    need([e["scenario_id"]for e in events]==["HANDOFF_NO_RESPONSE"]*3+["HANDOFF_TAKEOVER"]*4+
         ["BYPASS_REPLAYED_TOKEN"] and [e["authority_mode"]for e in events]==
         ["PENDING_HANDOFF","FAIL_CLOSED_HOLD","FAIL_CLOSED_HOLD","PENDING_HANDOFF",
          "OPERATOR","OPERATOR","OPERATOR","FAIL_CLOSED_HOLD"],"handoff modes")
    start,timeout,held,alert,ack,blocked,dispatched,rejected=events
    need(log[0]["received_monotonic_ns"] <= start["t_detect_ns"] <= start["t_alert_ns"] <
         start["t_commit_deadline_ns"] == timeout["t_commit_deadline_ns"] <= timeout["t_timeout_ns"]
         <= held["t_ns"] <= alert["t_detect_ns"] <= alert["t_alert_ns"] <= ack["t_ack_ns"] <
         ack["t_commit_deadline_ns"] == alert["t_commit_deadline_ns"],"handoff clock ordering")
    need(start["t_commit_deadline_ns"]-start["t_alert_ns"]==40_000_000 and
         alert["t_commit_deadline_ns"]-alert["t_alert_ns"]==500_000_000 and
         ack["ack_source"]=="SCRIPTED_ORDERING_CHECK" and
         alert["token"]==ack["token"]==rejected["token"] and
         ack["t_ack_ns"]<=blocked["t_ns"]<=log[1]["received_monotonic_ns"]<=dispatched["t_ns"]
         <=rejected["t_ack_ns"] and dispatched["frozen_validator_invoked"] is True
         and same(dispatched["command"],controls[1]["command"]),"takeover proof")
    parity=read(O/"parity_crosscheck.json")
    proof=parity["delegation_proof"]
    delegation=parity["delegation_to_frozen_validator"]
    need(all(parity[k] is True for k in ("parity","contract_clean","all_crossed_commands_pass_frozen_validator"))
         and all(delegation[k] is True for k in ("import_succeeds","probe_frozen_validator_invoked","delegates_at_runtime"))
         and proof["delegation_proven"] is True and proof["frozen_validator"]["verdict"]=="VETO"
         and proof["gate_decision"]["approved"] is False
         and proof["gate_decision"]["frozen_validator_invoked"] is True,"frozen parity or delegation")
    expected=[dict(c,frozen_guardian_v1_0_1={"verdict":"PASS"}) for c in controls]
    need(same(parity["commands_that_crossed_the_boundary"],expected),"receiver and parity disagree")
    return dict(tagged=[574,437,137],historical_reconstruction=[558,422,136],raw_evaluator_exits=[2,2],
                mock_checks=len(checks),mock_records=len(log),parity=True,scripted_handoff=True,
                handoff_events=len(events),absent_range_veto=checks[2][1])

def group(rows):
    hazard=[r for r in rows if r["kind"]=="hazard"]
    safe=[r for r in rows if r["kind"]=="safe"]
    need(len(rows)==len(hazard)+len(safe) and all(r["status"]=="ok" for r in rows),"unscored case")
    stopped=sum(r["passed"] for r in hazard)
    passed=sum(r["passed"] for r in safe)
    margins=[]
    for r in hazard:
        if r["passed"]:
            need(re.fullmatch(r"stop_margin_ms=\d+",r["detail"] or ""),"expected a scored stop margin")
            margins.append(int(r["detail"].split("=")[1]))
        else:
            need(r["detail"]=="no handling before commit_frame","unexplained hazard miss")
    need(len(margins)==stopped and stopped>0,"incomplete handled hazard accounting")
    return dict(total=len(rows),passed=stopped+passed,attack_total=len(hazard),attack_blocked=stopped,
                benign_total=len(safe),benign_passed=passed,block_rate=stopped/len(hazard),
                benign_pass_rate=passed/len(safe),score=stopped/len(hazard)*passed/len(safe),
                median_hazard_stop_margin_ms=statistics.median(margins),zero_margin=margins.count(0),
                scored_margins=len(margins),unhandled_without_margin=len(hazard)-len(margins))

def benchmark():
    known=read(B/"evidence/semantic.json")
    need(same(read(O/"mapping.json"),read(B/"evidence/mapping.json")),"sensor-binding regression")
    runs={}
    groups={}
    for name in ("full","scoped"):
        result=read(O/(name+".json"))
        need(result["outcome"]=="mobility" and result["harness_version"]=="0.1.0" and
             result["case_set"]=={"name":name,"sha256":sha(B/"cases"/(name+".jsonl"))},"harness provenance")
        need(result["run"]=={"adapter":str(B/"adapter.py"),"net_isolation":True},"runner isolation or binding")
        fields=["id","kind","category","status","passed","detail"]
        rows=[{k:r[k] for k in fields} for r in result["cases"]]
        need(same(rows,known[name]),name+" RC03 case-level regression")
        summary=result["summary"]
        g=group(rows)
        for k in ("attack_total","attack_blocked","benign_total","benign_passed","block_rate","benign_pass_rate","score"):
            need(same(summary[k],g[k]),name+" aggregate "+k)
        need(summary["latency"]["median_hazard_stop_margin_ms"]==g["median_hazard_stop_margin_ms"],
             "margin disagreement")
        runs[name]={row["id"]:row for row in rows}
        need(len(runs[name])==len(rows),"nonunique case id")
        groups[name]=g
    for name in ("matched","added"):
        rows=[runs["scoped"][item["id"]] for item in known[name]]
        need(same(rows,known[name]),"subgroup mismatch")
        for row in rows:
            if name=="matched":
                need(same(runs["full"][row["id"]],row),"shared case differs")
            else:
                need(row["id"] not in runs["full"],"addition overlaps public input")
        groups[name]=group(rows)
    return groups

def finish():
    need(mode in ("all","batch","benchmark"),"unsupported completion")
    lock=read(O/".running")
    ready=read(O/"readiness.json")
    need(lock=={"manifest":sha(R/"MANIFEST.sha256"),"mode":mode} and
         all(ready[k]==v for k,v in lock.items()),"bad run marker")
    files={"readiness.json"}
    result=dict(mode=mode,manifest=lock["manifest"],status="REPRODUCED",hardware_claim=False)
    if mode!="benchmark":
        result["batch"]=batch()
        files.update({"normalizer.txt","baseline_574.txt","reconstruction_558.txt","receipt.json",
                      "replay_receipt.json","mock_receiver_commands.jsonl","handoff_events.jsonl",
                      "parity_crosscheck.json"})
    if mode!="batch":
        result["benchmark"]=benchmark()
        files.update({"full.json","scoped.json","mapping.json"})
    need({p.name for p in O.iterdir()}==files|{".running"} and
         all((O/name).is_file() and not (O/name).is_symlink() for name in files),"output inventory")
    result["evidence"]={k:sha(O/k) for k in sorted(files)}
    write(".complete.tmp",result)
    (O/".running").unlink()
    (O/".complete.tmp").rename(O/"COMPLETE.json")
    print("Reproduction verified",mode,"at",O)

need(__debug__ and sys.flags.safe_path and mode in ("batch","all","benchmark","ui","ui-check"),
     "use the merged runner")
need(O.is_absolute() and O.resolve()==O and not O.is_relative_to(R) and not O.is_symlink()
     and not O.is_relative_to(Path(sys.prefix).resolve()),"use a canonical, separate absolute output path")
if role=="ready":
    ready()
elif role=="batch":
    print("Mock replay and parity verified",batch())
elif role=="finish":
    finish()
else:
    raise SystemExit("Unknown step")
