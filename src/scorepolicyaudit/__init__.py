# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Local auditing of binary decision and withholding policies."""
from .core import VERSION as __version__, AuditError
from .validation import load_scores, load_labels, register
from .threshold import freeze, apply
from .metrics import evaluate
from .replay import replay
from .comparison import compare
from .contrast import contrast_bounds

from .eligibility import check_eligibility
from .reporting import audit_report, format_report

__all__ = ["check_eligibility", "audit_report", "format_report",
           "freeze", "apply", "evaluate", "replay", "compare", "contrast_bounds",
           "register", "load_scores", "load_labels", "AuditError", "__version__"]
