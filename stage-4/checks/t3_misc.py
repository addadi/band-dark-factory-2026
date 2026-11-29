from runner import test
from lib import *
import os, re

REPO = os.environ.get("RESULT_REPO", "/var/tmp/band-v7/result")
STAGE_DIR = os.environ.get("STAGE_DIR", "stage-3")

@test("RUN.1-runmd-names-this-stage", "§2 RUN.md has a command that builds and starts the service without manual setup: it must build THIS stage's folder (no stale stage name from the copied folder)")
def _(s):
    p = os.path.join(REPO, STAGE_DIR, "RUN.md")
    if not os.path.exists(p): raise Skip("RUN.md not found at %s" % p)
    txt = open(p).read()
    cmds = [l for l in txt.splitlines() if "docker build" in l]
    check(cmds, "RUN.md has no `docker build` command")
    me = STAGE_DIR
    others = re.findall(r"stage-\d+", "\n".join(cmds))
    stale = [x for x in others if x != me]
    check(not stale, "RUN.md names other stages: %r (this folder is %s)" % (sorted(set(stale)), me))
    check(any(me in l for l in cmds) or any(" . " in l or l.rstrip().endswith(".") for l in cmds), "the documented build command does not point at %s: %r" % (me, cmds))
    check("docker run" in txt and "PORT" in txt, "RUN.md must show a docker run with -e PORT")
    check(os.path.exists(os.path.join(REPO, STAGE_DIR, "Dockerfile")), "Dockerfile missing")
