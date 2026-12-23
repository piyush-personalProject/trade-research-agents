"""Print that survives rich FileProxy recursion.

CrewAI's rich live display replaces sys.stdout with a FileProxy that can
reference itself; plain print() then recurses to RecursionError/segfault.
safe_print writes to the real stream (sys.__stdout__) directly, bypassing
any proxy, and never raises.
"""

import sys


def safe_print(*args, **kwargs) -> None:
    sep = kwargs.get("sep", " ")
    end = kwargs.get("end", "\n")
    text = sep.join(str(a) for a in args) + end
    stream = sys.__stdout__ or sys.stdout
    try:
        stream.write(text)
        stream.flush()
    except Exception:
        try:
            sys.__stderr__.write(text)
        except Exception:
            pass
