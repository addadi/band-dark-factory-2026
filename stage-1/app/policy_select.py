"""The one policy switch (Optimizer-owned). "start" = the §12 starting policy, "opt" = policy_opt."""
POLICY = "start"


def get():
    if POLICY == "opt":
        from . import policy_opt as mod
    else:
        from . import policy_start as mod
    return mod
