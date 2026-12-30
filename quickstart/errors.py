# SPDX-License-Identifier: MIT
"""Give a corrective action without printing row values or identifiers."""
import re

HINTS = {
    "invalid CSV columns": "Match the template headers and column order exactly. Save as UTF-8.",
    "invalid CSV encoding or quoting": "Save UTF-8 CSV with balanced quotes.",
    "binary label required": "Use the strings 0 and 1 in y_true. Do not leave cells empty.",
    "empty table": "Supply at least one observation and its label on each side.",
    "label ID set mismatch": "Match every score to exactly one label within each input.",
    "outside probability scale": "Supply probabilities in [0,1] or register the correct scale.",
    "metadata fields": "Use the exact keys in metadata.json from the template.",
    "manifest requires nonempty strings": "Use nonblank strings for all metadata values.",
    "evaluation split required": "Use a test or external split for evaluation.",
    "split": "Use a test or external split for evaluation.",
    "score precision": "Declare decimal or binary64 precision in metadata.json.",
    "score scale": "Declare probability, logit or real in metadata.json.",
    "invalid numeric syntax": "Check the score and cutoff. Supply finite decimal numbers.",
    "nonfinite or unsupported numeric precision": "Use finite scores and supported precision.",
    "invalid number": "Provide valid finite scores and a numeric cutoff.",
    "binary64 range": "Check the numeric range and registered precision.",
    "manual cutoff needs a reason and no source": "Explain the fixed cutoff with --reason.",
}

ISSUES = {
    "id_mismatch": "Left and right must contain the same observation IDs, including leading zeros.",
    "group_mismatch": "Keep the same group_id for each observation on both sides.",
    "label_mismatch": "The two labels for an observation disagree. Check the source labels.",
    "label_availability_mismatch": "Supply both label files.",
    "undeclared_or_protected": "Check the intended changes and protected experiment fields.",
    "insufficient_candidates": "Check the number of rows eligible for withholding.",
    "unreadable_run": "Restore the saved records or generate a fresh audit.",
    "invalid_run": "Check the saved records and regenerate from the original inputs.",
}


def explain(exc):
    error = str(exc)
    if re.fullmatch(r"duplicate ID at row [0-9]+", error):
        return error + ". Use unique observation IDs in each file."
    if re.fullmatch(r"missing or malformed fields at row [0-9]+", error):
        return error + ". Check blanks, column counts and surrounding spaces."
    return HINTS.get(error, "Invalid input. Check the CSV files and metadata against the template.")


def eligibility(result):
    messages = []
    for issue in result.get("issues", []):
        key = issue.get("code")
        if key in ISSUES:
            messages.append(key + ". " + ISSUES[key])
    return "Comparison blocked. " + (" ".join(messages) or "Review the paired input definitions.")
