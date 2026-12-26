"""Bounded paired feedback. No model calls or writes."""
import json
import sys


def validate(f):
    if not (isinstance(f, dict) and set(f) == {"context", "sample", "method", "baseline", "valid"}
            and type(f["valid"]) is bool and all(isinstance(f[k], str) and 0 < len(f[k]) <= 64
            and f[k].strip() == f[k] and f[k].isprintable() for k in ("context", "sample", "method", "baseline"))):
        raise ValueError("feedback 需要 context/sample/method/baseline 短标签和 valid 布尔值")


def compare(rows):
    # Earliest observation per sample and method. Contradictions quarantine the pair.
    if not rows:
        return None
    for row in rows:
        validate(row["feedback"])
        if type(row.get("passed")) is not bool:
            raise ValueError("passed 必须是布尔值")
    last = rows[-1]["feedback"]
    if not last["valid"]:
        return None
    base = last["baseline"]
    peers = {}
    samples = {}
    for row in rows:
        f = row["feedback"]
        if f["context"] != last["context"] or f["baseline"] != base:
            continue
        method = f["method"]
        if method != base:
            peers[method] = None
        sample = samples.setdefault(f["sample"], {})
        # An explicitly invalid trial cancels earlier credit for this observation.
        sample.setdefault(method, set()).add(row["passed"] if f["valid"] else None)
    scores = []
    for method in peers:
        wins = losses = ties = 0
        for sample in samples.values():
            a, b = sample.get(base, set()), sample.get(method, set())
            if len(a) != 1 or len(b) != 1 or None in a or None in b:
                continue
            wins += b == {True} and a == {False}
            losses += b == {False} and a == {True}
            ties += a == b
        scores.append(dict(method=method, wins=wins, losses=losses, ties=ties,
                           score=(wins-losses)/(wins+losses+ties+2)))
    scores.sort(key=lambda x: -x["score"])
    pick = None
    if scores and scores[0]["wins"] >= 2 and scores[0]["losses"] == 0 and (
            len(scores) == 1 or scores[0]["score"] > scores[1]["score"]):
        pick = scores[0]["method"]
    return dict(context=last["context"], baseline=base, comparisons=scores[:5], candidate=pick,
                reason="仅建议在新样本复验，不更改路线或验收。" if pick else "尚无明确优势，保留基线。")


def project_feedback(s, states, eligible=None):
    for k, state in states.items():
        ev = s["evidence"].get(k, {})
        if state not in ("已核验", "核验失败") or not ev.get("feedback"):
            continue
        old = [h.get("prior_evidence", {}).get(k) for h in s["history"][-64:]]
        rows = [x for x in old + [ev] if x and x.get("signature") == ev["signature"] and x.get("feedback")
                and (x is ev or eligible is None or eligible(x))]
        # Old records might contain unrelated fields from before the extension.
        try:
            result = compare(rows)
        except (ValueError, KeyError, TypeError):
            continue
        if result:
            return dict(test=k, **result)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Read a JSON array of paired trials from stdin; compare the last 65.")
    parser.parse_args()
    try:
        rows = json.load(sys.stdin)
        if not isinstance(rows, list):
            raise ValueError("expected an array")
        print(json.dumps(compare(rows[-65:]), ensure_ascii=False))
    except (ValueError, TypeError, KeyError) as exc:
        parser.error(str(exc))
