"""SmartGrid v3 process disciplines — the status engine moved to
global/utils/core/process_status.py (shared with the CLI `cbflow flow process`
and the RACE engine hook). This module IS that module (sys.modules alias), so
`from . import process` and patches of process.<name> act on the shared code."""
import os
import sys

_UTILS = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
if _UTILS not in sys.path:
    sys.path.insert(0, _UTILS)

from core import process_status as _ps  # noqa: E402

sys.modules[__name__] = _ps
