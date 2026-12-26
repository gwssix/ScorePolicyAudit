# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Small, deterministic synthetic inputs. No production data required."""
import csv
from pathlib import Path
from scorepolicyaudit import register

META = dict(task="synthetic", cohort="toy", unit="row", positive_definition="one",
            window="index", split="test", model="demo", checkpoint="v1", fold="0",
            seed="42", scale="probability", transform="identity", precision="decimal")
IDS = ("A", "B", "C", "D")
S1 = ("0.375", "0.625", "0.875", "0.125")
S2 = ("0.875", "0.625", "0.375", "0.125")
Y = (1, 0, 1, 0)


def write(path, values=S1, labels=Y, *, ids=IDS, groups=None, order=None, **kwargs):
    root = Path(path)
    root.mkdir(parents=True, exist_ok=True)
    order = range(len(ids)) if order is None else order
    with (root / "scores.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["observation_id", "score"] + ([] if groups is None else ["group_id"]))
        for i in order:
            writer.writerow([ids[i], values[i]] + ([] if groups is None else [groups[i]]))
    if labels is not None:
        with (root / "labels.csv").open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["observation_id", "y_true"])
            writer.writerows(zip(ids, labels))
    register(root, META | kwargs, labeled=labels is not None)
    return root
