"""Only new project logic. Inputs satisfy the pre-existing checked data contract."""
import scorepolicyaudit as spa


def residual(folder, metadata, cutoff, rule, rate):
    spa.register(folder, metadata)
    scores = spa.load_scores(folder)
    policy = spa.freeze(cutoff=cutoff, reason="fixed public transfer test")
    rows = spa.apply(scores, policy, withholding=(rule, rate))
    result = spa.evaluate(rows, spa.load_labels(folder))
    def interval(name):
        keys = (name + "_min", "remaining_" + name, name + "_max")
        return tuple(result.metrics[k].value for k in keys)
    weights = dict(zip(scores.ids, rows.allocation.weights, strict=True))
    return rows.allocation.k, weights, interval("fn"), interval("fp")