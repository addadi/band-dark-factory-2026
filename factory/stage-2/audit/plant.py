#!/usr/bin/env python3
"""Plant faults on throwaway copies outside version control.
usage: plant.py <worktree> <faults.json> <out.md>  ; env TEST_CMD = shell command run in the copy's stage-1 dir ({dir} = that dir); exit!=0 => detected.
faults.json: [{"id","rank","clause","file","pattern"(regex),"repl","count"(default 1),"why"}]
A pattern that does not match exactly `count` times => invalid."""
import json, os, re, shutil, subprocess, sys
wt, fj, out = sys.argv[1:4]
cmd = os.environ["TEST_CMD"]
scratch = "/var/tmp/dx-auditor/faults"
rows = []
for f in json.load(open(fj)):
    d = os.path.join(scratch, f["id"]); shutil.rmtree(d, ignore_errors=True)
    shutil.copytree(os.path.join(wt, "stage-2"), os.path.join(d, "stage-2"), ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    p = os.path.join(d, "stage-2", f["file"]); s = open(p).read()
    n = len(re.findall(f["pattern"], s, re.M))
    if n != f.get("count", 1):
        rows.append((f, "invalid", "pattern matched %d times" % n)); continue
    open(p, "w").write(re.sub(f["pattern"], f["repl"], s, flags=re.M))
    r = subprocess.run(cmd.replace("{dir}", os.path.join(d, "stage-2")), shell=True, capture_output=True, text=True, timeout=900)
    txt = r.stdout + r.stderr
    first = next((l for l in txt.splitlines() if re.search(r"FAILED|FAIL |Error|assert", l)), "")
    rows.append((f, "detected" if r.returncode else "SURVIVED", first[:160]))
with open(out, "w") as o:
    o.write("| id | rank | clause | fault | result | first failing test |\n|---|---|---|---|---|---|\n")
    for f, v, t in rows:
        o.write("| %s | %s | %s | %s | %s | %s |\n" % (f["id"], f["rank"], f["clause"], f["why"], v, t.replace("|", "/")))
    c = sum(1 for _, v, _ in rows if v == "detected"); u = sum(1 for _, v, _ in rows if v != "invalid")
    o.write("\ncatch rate: %d/%d (invalid excluded)\n" % (c, u))
print(open(out).read())
