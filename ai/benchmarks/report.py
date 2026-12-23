"""Pair the same audio before aggregating. Never export speech or transcripts."""
import argparse
import csv
import json
import math
import re
import unicodedata
from pathlib import Path


def normalize(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold()))


def distance(a, b):
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            row.append(min(prev[j] + 1, row[-1] + 1, prev[j - 1] + (x != y)))
        prev = row
    return prev[-1]


def pct(x, n):
    return round(100 * x / n, 3) if n else None


def quantile(values, q):
    if not values:
        return None
    v = sorted(values)
    pos = (len(v) - 1) * q
    i = int(pos)
    return round(v[i] + (v[math.ceil(pos)] - v[i]) * (pos - i), 3)


def measure(rows):
    latencies = []
    word_err = char_err = words = chars = single = correct = rejected = 0
    wrong = accepted_wrong = silence = heard_silence = invalid = blocked = failures = 0
    speech = exact = 0
    for r in rows:
        failed = r["status"] == "failure"
        failures += failed
        if r["condition"] == "invalid":
            invalid += 1
            blocked += r["status"] == "invalid"
            continue
        pred = normalize(r["hypothesis"])
        if r["condition"] == "silence":
            silence += 1
            heard_silence += r["status"] == "accepted"
            continue
        ref = normalize(r["ref"])
        if not ref:
            raise ValueError("Empty ground truth")
        speech += 1
        if not failed:
            latencies.append(r["ms"])
        rejected += r["status"] == "rejected"
        exact += pred == ref
        words += len(ref.split())
        word_err += distance(ref.split(), pred.split())
        letters = ref.replace(" ", "")
        chars += len(letters)
        char_err += distance(letters, pred.replace(" ", ""))
        if len(ref.split()) == 1:
            single += 1
            correct += pred == ref
        if r["wrong_target"]:
            target = normalize(r["wrong_target"])
            if not target or target == ref:
                raise ValueError("Wrong target must differ from the reference")
            wrong += 1
            accepted_wrong += pred == target
    return dict(n=len(rows), speech=speech, words=words, word_edits=word_err,
                wer_pct=pct(word_err, words), chars=chars, char_edits=char_err,
                cer_pct=pct(char_err, chars), exact_utterances=exact,
                exact_pct=pct(exact, speech), single_words=single, correct_words=correct,
                word_accuracy_pct=pct(correct, single), wrong_trials=wrong,
                wrong_accepts=accepted_wrong, wrong_accept_pct=pct(accepted_wrong, wrong),
                silent=silence, silence_accepts=heard_silence,
                silence_false_accept_pct=pct(heard_silence, silence),
                rejected=rejected, reject_pct=pct(rejected, speech), invalid=invalid,
                blocked=blocked, failures=failures, p50_ms=quantile(latencies, .5),
                p95_ms=quantile(latencies, .95))


def paired(runs):
    def key(run):
        return (run["threads"], run["decode"], [
            tuple(row[k] for k in ("lang", "source", "sample", "condition",
                                    "sha256", "ref", "wrong_target")) for row in run["rows"]])
    if not runs or any(key(run) != key(runs[0]) for run in runs):
        raise ValueError("Unpaired inputs or inconsistent settings")
    for device in {r["device"] for r in runs}:
        if sorted(r["model"] for r in runs if r["device"] == device) != ["base", "small"]:
            raise ValueError("Require both models per device")


def aggregate(runs):
    paired(runs)
    groups = []
    for run in runs:
        for lang in ["en", "ms"]:
            for source in ["human", "synthetic", "control"]:
                rows = [r for r in run["rows"] if r["lang"] == lang and r["source"] == source]
                if not rows:
                    raise ValueError("Missing cohort")
                conditions = ["all"] + sorted({r["condition"] for r in rows})
                for condition in conditions:
                    subset = [r for r in rows if condition == "all" or condition == r["condition"]]
                    groups.append(dict(model=run["model"], device=run["device"], lang=lang,
                                       source=source, condition=condition, **measure(subset)))
    return groups


def chart(groups, path, metric, title, unit):
    rows = [g for g in groups if g["condition"] == "all" and g["source"] != "control"]
    scale = max(1, max(r[metric] for r in rows if r[metric] is not None))
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="850" height="{102+len(rows)*39}" role="img">',
           f'<title>{title}</title>', '<rect width="100%" height="100%" fill="#f5f8fc"/>',
           '<g font-family="Arial,sans-serif" fill="#142941">',
           f'<text x="24" y="32" font-size="22" font-weight="bold">{title}</text>',
           '<text x="24" y="57" font-size="14">Lower is better · EN English · MS Malay · synthetic includes stress tests</text>']
    for i, r in enumerate(sorted(rows, key=lambda g: (g["device"],g["source"],g["lang"],g["model"]))):
        y = 82 + i * 39
        v = r[metric]
        width = round(v / scale * 450) if v is not None else 0
        label = f"{r['lang'].upper()}   {r['source']} / {r['model']} {r['device'].upper()}"
        color = "#115e8a" if r["model"] == "base" else "#087765"
        value = f"{v:.1f}{unit}" if v is not None else "N/A"
        svg += [f'<text x="24" y="{y+15}">{label}</text>',
                f'<rect x="264" y="{y}" width="{width}" height="19" fill="{color}"/>',
                f'<text x="{276+width}" y="{y+15}">{value}</text>']
    path.write_text("\n".join(svg + ["</g></svg>"]) + "\n", encoding="utf8")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("raw", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--cuda-error", default="")
    args = p.parse_args()
    runs = [json.loads(f.read_text()) for f in sorted(args.raw.glob("*-*.json"))]
    groups = aggregate(runs)
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    data = dict(runs=[{k: v for k, v in run.items() if k != "rows"} for run in runs],
                cuda_error=args.cuda_error or None, metrics=groups,
                cases=[{k: v for k,v in r.items() if k not in ("hypothesis", "ref", "wrong_target")}
                       | {"model":run["model"], "device":run["device"], **measure([r])}
                       for run in runs for r in run["rows"]])
    (out / "summary.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")
    with (out / "comparison.csv").open("w", newline="", encoding="utf8") as f:
        writer = csv.DictWriter(f, fieldnames=list(groups[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(groups)
    chart(groups, out / "wer.svg", "wer_pct", "Word error rate", "%")
    chart(groups, out / "latency.svg", "p95_ms", "Warm speech latency · P95", " ms")


if __name__ == "__main__":
    main()
