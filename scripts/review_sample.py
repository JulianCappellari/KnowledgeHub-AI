"""Draw a reproducible sample of grounded answers for a human support (entailment) review.

Citation validation proves that a quote exists, is current and is authorized; it does not
prove that the quote supports the claim. The spec requires a human to check a sample.
This script reads evaluation reports and writes a CSV with one row per sampled answer and
empty columns for the reviewer's verdict: supported / partial / unsupported.
"""

import argparse
import csv
import json
import random
from pathlib import Path


def grounded_answers(report: dict, source: str) -> list[dict]:
    rows = []
    for item in report.get("results", []):
        if item.get("iteration", 1) != 1:
            continue
        if "outcome" in item and item["outcome"] != "grounded":
            continue
        if "abstained" in item and item["abstained"]:
            continue
        quotes = item.get("quotes") or [c["quote"] for c in item.get("citations", []) if isinstance(c, dict)]
        if not quotes:
            continue
        rows.append({"source": source, "case": item.get("id", ""), "question": item["question"],
                     "answer": item["answer"], "notice": item.get("notice", ""), "quotes": "\n---\n".join(quotes)})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    parser.add_argument("--size", type=int, default=20)
    parser.add_argument("--seed", type=int, default=20261129)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    pool = []
    for path in args.reports:
        pool += grounded_answers(json.loads(path.read_text(encoding="utf-8")), path.name)
    sample = random.Random(args.seed).sample(pool, min(args.size, len(pool)))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "n", "source", "case", "question", "answer", "notice", "quotes", "verdict", "reviewer", "notes"])
        writer.writeheader()
        for number, row in enumerate(sample, 1):
            writer.writerow({"n": number, **row, "verdict": "", "reviewer": "", "notes": ""})
    print(f"{len(sample)} of {len(pool)} grounded answers written to {args.output}")


if __name__ == "__main__":
    main()
