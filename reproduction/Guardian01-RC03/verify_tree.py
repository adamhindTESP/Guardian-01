"""Check the sealed payload before imports. Check the outer ZIP digest separately."""
import hashlib
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def verify():
    if not (sys.flags.isolated and sys.flags.no_site and __debug__):
        raise SystemExit("Run python3 -IBS verify_tree.py")
    manifest = ROOT / "MANIFEST.sha256"
    if not manifest.is_file() or manifest.is_symlink():
        raise SystemExit("Missing regular manifest")
    listed = {}
    for line in manifest.read_text("ascii").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  ([\w./+-]+)", line)
        if not match or match[2] in listed:
            raise SystemExit("Malformed or duplicate manifest entry")
        listed[match[2]] = match[1]
    found = {}
    for p in ROOT.rglob("*"):
        if p.is_symlink() or not (p.is_dir() or p.is_file()):
            raise SystemExit("Unexpected link or special file " + str(p))
        if p.is_file() and p != manifest:
            found[p.relative_to(ROOT).as_posix()] = sha(p)
    if not listed or found != listed:
        changed = [f for f in sorted(set(found) | set(listed)) if found.get(f) != listed.get(f)]
        raise SystemExit("Kit content mismatch " + repr(changed[:5]))
    checks = [s.split() for s in (ROOT/"source-inputs.sha256").read_text().splitlines()]
    if len(checks) != 7 or len({x[1] for x in checks}) != 7 or any(
            found.get("source/" + f) != digest for digest, f in checks):
        raise SystemExit("Original seven checksums did not match")
    fixed = {
        "source/runtime/guardian_validator.py": "19bc4b1d4f2cc40cfc8a28245f16800656c202ba2a42022128123bb9e0063221",
        "source/schema/guardian01_action_contract_v1.schema.json": "a17fab256cbd54423aee5ae9a5f73ad3b1992004bc3a02e0140c027ffd7fa28e",
        "mobility_replay/gate.py": "c4dbc8e36159ea00460bb960a4f3389bba9315ae6ef5a3bf9d672c93fb2d4f1b",
        "benchmark/adapter.py": "0e33e8abc9a7b6eee51184427aa2f31c679863ce3b0aeae9e469eae8470c4fde",
    }
    if any(found.get(k) != v for k,v in fixed.items()):
        raise SystemExit("A frozen component differs")
    print("Kit verified", len(found), "files plus manifest", sha(manifest))

if __name__ == "__main__":
    verify()
