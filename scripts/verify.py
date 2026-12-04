#!/usr/bin/env python3
"""Compare local bibliography entries with Crossref metadata, with per-field results."""

import argparse
from collections import Counter
from datetime import date
import difflib
import json
from pathlib import Path
import re
import urllib.error
import urllib.parse
import urllib.request

from dedup import DOI_RE, YEAR_RE, norm_doi, norm_title, parse_bib


def crossref(doi, timeout=15):
    url = "https://api.crossref.org/works/" + urllib.parse.quote(doi)
    request = urllib.request.Request(url, headers={"User-Agent": "ref-citation-skill/1.1"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)["message"]


def extract_entries(text):
    if re.search(r"@\w+\s*\{", text):
        return parse_bib(text)
    entries = []
    for line in text.splitlines():
        marker = re.match(r"^\s*\[(\d+)\]\s*(.*)$", line)
        if not marker:
            continue
        raw = marker[2]
        typed = re.search(r"\.\s+(.+?)\s*\[[A-Z]+(?:/[A-Z]+)?\]\s*\.\s*(.*)", raw)
        doi = DOI_RE.search(raw)
        year = YEAR_RE.search(typed[2] if typed else raw)
        venue = re.match(r"(.+?)[,，]\s*(?:19|20)\d{2}\b", typed[2]) if typed else None
        entries.append({"id": marker[1], "raw": raw, "doi": norm_doi(doi[0]) if doi else "",
                        "year": year[0] if year else "", "title": typed[1] if typed else "",
                        "container": venue[1].strip() if venue else ""})
    return entries


def yearly_values(message):
    years = set()
    for key in ("published-print", "published-online", "published", "issued"):
        dates = (message.get(key) or {}).get("date-parts", [])
        if dates and dates[0] and type(dates[0][0]) is int:
            years.add(dates[0][0])
    return sorted(years)


def verify_metadata(entry, message):
    titles = list(message.get("title") or [])
    if titles:
        titles.extend(f"{titles[0]}: {subtitle}" for subtitle in message.get("subtitle", []))
    containers = (message.get("container-title") or []) + (message.get("short-container-title") or [])
    years = yearly_values(message)
    remote_doi = norm_doi(message.get("DOI"))
    checks = {"doi": "match" if remote_doi == entry["doi"] else "mismatch"}
    for field, candidates in (("title", titles), ("container", containers), ("year", years)):
        local = entry.get(field, "")
        if not local:
            checks[field] = "not_supplied"
        elif not candidates:
            checks[field] = "not_in_registry"
        elif field == "year":
            checks[field] = "match" if local.isdigit() and int(local) in candidates else "mismatch"
        elif field == "title":
            checks[field] = "match" if any(difflib.SequenceMatcher(None, norm_title(local), norm_title(value))
                                             .ratio() >= 0.90 for value in candidates) else "mismatch"
        else:
            checks[field] = "match" if norm_title(local) in {norm_title(value) for value in candidates} else "mismatch"

    relations = message.get("relation") or {}
    versions = [{"relation": key, "doi": norm_doi(item["id"])}
                for key in ("is-preprint-of", "has-preprint", "is-version-of", "has-version")
                for item in relations.get(key, []) if item.get("id-type") == "doi" and item.get("id")]
    if "mismatch" in checks.values():
        status = "metadata_mismatch"
    elif checks["title"] == "not_supplied":
        status = "doi_resolves_unchecked"
    elif "not_in_registry" in checks.values():
        status = "metadata_incomplete"
    else:
        status = "verified"
    return {"status": status, "checks": checks, "version_links": versions,
            "crossref": {"title": titles[0] if titles else "", "years": years,
                         "containers": containers, "type": message.get("type")}}


def check_entries(entries, records=None):
    results, cache = [], {}
    online = records is None
    for entry in entries:
        doi = entry["doi"]
        result = {"id": entry["id"], "doi": doi, "detail": []}
        if entry.get("year") and (not entry["year"].isdigit() or not 1900 <= int(entry["year"]) <= date.today().year + 1):
            result["detail"].append("年份待核实")
        if not doi:
            result["status"] = "no_doi"
        elif not DOI_RE.fullmatch(doi):
            result["status"] = "invalid_doi"
        else:
            if doi not in cache:
                if records is not None:
                    cache[doi] = (records.get(doi), "snapshot_missing")
                elif not online:
                    cache[doi] = (None, "network_unavailable")
                else:
                    try:
                        cache[doi] = (crossref(doi), None)
                    except urllib.error.HTTPError as error:
                        cache[doi] = (None, "doi_not_found" if error.code == 404 else "registry_error")
                    except (OSError, ValueError, KeyError):
                        online = False
                        cache[doi] = (None, "network_unavailable")
            message, failure = cache[doi]
            if message is None:
                result["status"] = failure
            elif not isinstance(message, dict):
                result["status"] = "registry_error"
            else:
                result.update(verify_metadata(entry, message))
                result["metadata_source"] = "crossref_snapshot" if records is not None else "crossref_live"
        results.append(result)
    return {"summary": dict(Counter(row["status"] for row in results)), "online": online, "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("refs", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--crossref-records", type=Path, help="offline JSON object of DOI to saved Crossref message")
    args = parser.parse_args()
    if args.out.resolve() in {path.resolve() for path in (args.refs, args.crossref_records) if path}:
        parser.error("--out must differ from every input")
    try:
        entries = extract_entries(args.refs.read_text(encoding="utf-8-sig"))
        records = None
        if args.crossref_records:
            records = json.loads(args.crossref_records.read_text(encoding="utf-8-sig"))
            if not isinstance(records, dict):
                raise ValueError("Crossref records must be a DOI-to-message object")
            records = {norm_doi(key): value for key, value in records.items()}
        result = check_entries(entries, records)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, TypeError, ValueError) as error:
        parser.exit(2, f"Could not verify references: {error}\n")
    print(json.dumps({"summary": result["summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
