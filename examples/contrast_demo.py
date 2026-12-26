# SPDX-FileCopyrightText: 2026 Dayoung Ryu
# SPDX-License-Identifier: MIT
"""Five synthetic observations. Run from the source root with -m examples.contrast_demo."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.fixtures import write
from scorepolicyaudit import apply, contrast_bounds, evaluate, freeze, load_labels, load_scores, replay


def main():
    with TemporaryDirectory(dir=".") as folder:
        root = Path(folder)
        target = write(
            root / "target", ids=("01", "1", "3", "4", "5"),
            values=("0.9", "0.9", "0.8", "0.1", "0.1"), labels=(0, 1, 0, 0, 0),
        )
        scores = load_scores(target)
        policy = freeze(cutoff="0.50", reason="synthetic reference")
        left = apply(scores, policy, withholding=("Highest", "0.20"))
        right = apply(scores, policy, withholding=("Random", "0.20"))
        labels = load_labels(target)
        highest = evaluate(left, labels, out=root)
        random = evaluate(right, labels, out=root)
        for run in (highest, random):
            check = replay(run.path, inputs=target, out=root)
            assert check["status"] == "PASS"

        result = contrast_bounds(highest, random.path / "record.json", out=root)
        assert result["status"] == "ok" and result["reason"] == "complete"
        saved = root / result["contrast_id"] / "contrast.json"
        assert json.loads(saved.read_bytes()) == result
        limits, p = result["bounds"], result["probability"]
        assert (limits["min"], limits["mean"], limits["max"]) == (-1, "0.1", 1)
        assert p == dict(lt="0.1", eq="0.7", gt="0.2", reversal="0.1")
        reverse = contrast_bounds(random, highest)
        assert reverse["probability"] == dict(lt="0.2", eq="0.7", gt="0.1", reversal="0.1")
        print(f"Random - Highest | remaining_fp | n={result['n']} k={result['k']}")
        print(f"min={limits['min']} mean={limits['mean']} max={limits['max']}")
        print(f"lt={p['lt']} eq={p['eq']} gt={p['gt']} reversal={p['reversal']}")


if __name__ == "__main__":
    main()
