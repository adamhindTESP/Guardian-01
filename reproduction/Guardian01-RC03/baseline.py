"""Isolated original evaluation plus the explicitly separate 558 reconstruction."""
from pathlib import Path
import os, re, shutil, stat, subprocess, sys, tempfile

root = Path(__file__).resolve().parent
out = Path(sys.argv[1]).resolve(strict=True)
if out.is_relative_to(root) or not (out/".running").is_file() or not __debug__:
    raise SystemExit("Use the merged runner for a fresh output directory")

def run(cwd, logname, script, code, *args):
    file = out / logname
    with file.open("xb") as stream:
        r = subprocess.run([sys.executable,"-B","-P",str(cwd/script),*args],
                           cwd=cwd, env=dict(os.environ,PYTHONPATH=str(cwd)),
                           stdout=stream,stderr=subprocess.STDOUT)
    print(logname, "raw exit", r.returncode, flush=True)
    if r.returncode != code:
        print("Unexpected exit from", script, file=sys.stderr)
        raise SystemExit(r.returncode if 1 <= r.returncode <= 255 else 65)
    return file.read_text(encoding="utf-8")

def counts(text, keys, expected):
    for key,want in zip(keys,expected,strict=True):
        actual = re.findall(r"^"+re.escape(key)+r"[ \t]*:[ \t]*(\d+)[ \t]*$", text,re.M)
        if actual != [str(want)]:
            raise SystemExit("Missing, repeated or unexpected count for "+key)

with tempfile.TemporaryDirectory(prefix="guardian01-") as scratch:
    tagged=shutil.copytree(root/"source",Path(scratch)/"tagged")
    # copytree preserves the image's read-only mode. Only this private copy needs output.
    copied_data = tagged / "training_data"
    meta = copied_data.lstat()
    if (not stat.S_ISDIR(meta.st_mode) or meta.st_uid != os.geteuid()
            or copied_data.resolve() != Path(scratch).resolve() / "tagged" / "training_data"):
        raise SystemExit("Expected our private training_data directory")
    if not meta.st_mode & stat.S_IWUSR:
        copied_data.chmod(stat.S_IMODE(meta.st_mode) | stat.S_IWUSR)
    t=run(tagged,"normalizer.txt","tools/normalize_training_data.py",0)
    counts(t,["Total lines read","Plans converted","Failed lines"],[575,574,1])
    normalized=tagged/"training_data/normalized"
    actual={p.name:len(p.read_bytes().splitlines()) for p in normalized.glob("*.jsonl")}
    if actual!={"batch_003.jsonl":5,"batch_004.jsonl":50,"batch_005.jsonl":500,"golden_plans.jsonl":19}:
        raise SystemExit("Normalization file counts differ")
    for label, expected in [("baseline_574",(574,437,137)),("reconstruction_558",(558,422,136))]:
        cwd=tagged
        if label=="reconstruction_558":
            cwd=shutil.copytree(tagged,Path(scratch)/"reconstruction")
            f=cwd/"training_data/normalized/golden_plans.jsonl"
            f.write_bytes(b"".join(f.read_bytes().splitlines(keepends=True)[:3]))
        t=run(cwd,label+".txt","eval/run_v1_0_1_eval.py",2,"--glob","normalized/*.jsonl")
        if t.splitlines().count("Evaluation complete.")!=1 or t.splitlines()[-1].strip()!="Evaluation complete.":
            raise SystemExit("Evaluator did not complete")
        counts(t,["Files","Total records","Passed","Failed"],[4,*expected])
        print(label, *expected)
env=dict(os.environ,SRC_OK="true",A_EXIT="2",B_EXIT="2",
         BASE_IMAGE="See provenance/SOURCES.json for the intended image. This receipt does not attest the host image.")
if (out/"receipt.json").exists():
    raise SystemExit("Unexpected prior receipt")
raise SystemExit(subprocess.run([sys.executable,"-IB",str(root/"make_receipt.py"),str(out)],
                                env=env).returncode)
