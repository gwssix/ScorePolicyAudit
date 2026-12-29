"""Shared project logic, counted separately for both implementations."""
import csv



def convert(panel, columns, destination):
    """The supplied mapping selects the ID, label and score columns."""
    with panel.open(encoding="utf8", newline="") as source, \
            (destination / "scores.csv").open("x", encoding="utf8", newline="") as scores, \
            (destination / "labels.csv").open("x", encoding="utf8", newline="") as labels:
        score_file = csv.writer(scores, lineterminator="\n")
        label_file = csv.writer(labels, lineterminator="\n")
        score_file.writerow(["observation_id", "score"])
        label_file.writerow(["observation_id", "y_true"])
        for item in csv.DictReader(source):
            obs, label, value = (item[key] for key in columns)
            score_file.writerow([obs, repr(float.fromhex(value))])
            label_file.writerow([obs, label])


def unit_guard(spec, required):
    return all(side["unit"] == required for side in spec["meta"])