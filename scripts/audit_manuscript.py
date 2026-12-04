"""Audit numbered citations in a final Markdown manuscript against quoted sources."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from dedup import DOI_RE, norm_doi
from renumber import MARKER_RE, parse_entries, parse_marker, split_manuscript


def normalize(text):
    return " ".join(text.split())


def reference_key(entry):
    doi = DOI_RE.search(entry)
    return norm_doi(doi[0]) if doi else sha256(normalize(entry).encode()).hexdigest()


def cited_points(text, heading=None):
    body, marker, refs, tail = split_manuscript(text, heading)
    entries, order = parse_entries(refs)
    if not marker or not entries or len(order) != len(entries):
        raise ValueError("The manuscript needs a bibliography with unambiguous numbered entries")
    points = []
    for fragment, offset in ((body, 0), (tail, len(text.splitlines()) - len(tail.splitlines()))):
        for match in MARKER_RE.finditer(fragment):
            if not match["cite"]:
                continue
            start = fragment.rfind("\n", 0, match.start()) + 1
            line = offset + fragment.count("\n", 0, start) + 1
            for number in dict.fromkeys(parse_marker(match["cite"])):
                entry = entries.get(number)
                points.append({"line": line, "column": match.start() - start + 1, "number": number,
                               "reference_key": reference_key(entry) if entry else None,
                               "text_before_marker": fragment[start:match.start()].strip()})
    return points


def position(entry):
    values = tuple(entry.get(key) for key in ("line", "column", "number"))
    if any(type(value) is not int or value < 1 for value in values):
        raise ValueError("Citation coordinates must be positive integers")
    return values


def check_evidence(point, record, sources):
    if not point["reference_key"] or record.get("reference_key") != point["reference_key"]:
        return "bibliography identity differs from the final manuscript"
    claim = normalize(record.get("claim", ""))
    if not claim or not normalize(point["text_before_marker"]).endswith(claim):
        return "claim does not end immediately before the current citation"
    if record.get("decision") != "supported":
        return "full-text semantic support is still pending or was not found"
    source = Path(record.get("source", ""))
    file = (sources / source).resolve()
    if source.is_absolute() or not file.is_relative_to(sources) or not file.is_file():
        return "source must be an available relative text file"
    start, end = record.get("start_line"), record.get("end_line")
    text = file.read_text(encoding="utf-8-sig").splitlines()
    if point["reference_key"].startswith("10."):
        front = re.sub(r"(10\.\d{4,9}/)[ \t]*\n[ \t]*", r"\1", "\n".join(text[:40]))
        identifiers = {norm_doi(match[0]) for match in DOI_RE.finditer(front)}
        if point["reference_key"] not in identifiers:
            return "source front matter does not identify the cited DOI"
    quote = normalize(record.get("quote", ""))
    if type(start) is not int or type(end) is not int or not 1 <= start <= end <= len(text) or not quote:
        return "source line range or quote is invalid"
    if quote not in normalize("\n".join(text[start - 1:end])):
        return "quote is absent from the stated source lines"
    return None


def audit(points, ledger, sources):
    counts = Counter(position(row) for row in ledger)
    indexed = {position(row): row for row in ledger}
    seen, checked = set(), []
    for point in points:
        key = position(point)
        seen.add(key)
        row = indexed.get(key)
        issue = ("citation has no evidence record" if row is None else
                 "citation has multiple evidence records" if counts[key] != 1 else
                 check_evidence(point, row, sources))
        checked.append({**point, "status": "review" if issue else "bound", "issue": issue,
                        "evidence": row})
    stale = [dict(zip(("line", "column", "number"), key)) for key in sorted(indexed.keys() - seen)]
    return {"citations": checked, "stale_records": stale,
            "passed": bool(checked) and not stale and all(row["status"] == "bound" for row in checked)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manuscript", type=Path, required=True)
    parser.add_argument("--refs-heading")
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if bool(args.ledger) != bool(args.sources):
        parser.error("--ledger and --sources are used together")
    if args.output.resolve() in {path.resolve() for path in (args.manuscript, args.ledger) if path}:
        parser.error("Output must differ from inputs")
    try:
        points = cited_points(args.manuscript.read_text(encoding="utf-8-sig"), args.refs_heading)
        if args.ledger:
            ledger = json.loads(args.ledger.read_text(encoding="utf-8-sig"))
            result = audit(points, ledger, args.sources.resolve())
        else:
            result = {"citations": points}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, AttributeError, TypeError) as error:
        parser.exit(2, f"Citation audit input error: {error}\n")
    return 0 if result.get("passed", not args.ledger) else 1


if __name__ == "__main__":
    raise SystemExit(main())
