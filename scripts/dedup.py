#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dedup.py — 参考文献去重与条目归并建议。

输入: 参考文献文件，支持两种形态：
  - 文本列表：每行一条，形如 "[1] 作者. 题名[J]. 刊名, 年, 卷(期): 页码."
  - BibTeX：@article{...} 等条目。

判据（按优先级）:
  1. doi_exact      DOI 规范化后完全一致 → 确定重复；
  2. title_exact    规范化题名（去标点空格、大小写归一）完全一致；
  3. fuzzy_surname_year  第一作者姓相同且年份相同且题名相似度 ≥ 0.85
                    → 候选重复，need_confirm=true，除非相似度 ≥ 0.97。

保留推荐: 正式发表版优先于预印本；字段完整（刊名+卷期页）优先。
防误合并: 同作者同年但题名相似度 < 0.60 的条目明确记为 distinct（不合并）。

输出: JSON 报告 {groups: [...], distinct_pairs: [...], entry_count: N,
duplicate_number_conflicts: [...]}。duplicate_number_conflicts 收录"同一编号
对应多条不同内容"的重号条目——这不是可合并的重复文献，而是编号冲突，
必须先修编号（renumber）再走合并流程。
用法: python3 dedup.py <refs 文件> --out report.json
"""
import argparse
import difflib
import json
import re
import sys

DOI_RE = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")
YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
CJK_RE = re.compile(r"[一-鿿]")


def norm_title(t):
    return re.sub(r"[^0-9a-z一-鿿]", "", (t or "").lower())


def norm_doi(d):
    return (d or "").strip().lower().rstrip(".,;。，；").replace("https://doi.org/", "").replace("http://doi.org/", "").replace("doi:", "").strip()


def first_surname(author_field):
    if not author_field:
        return ""
    first = re.split(r"\s+and\s+", author_field)[0].strip()
    if "," in first:  # "Last, First"
        return first.split(",", 1)[0].strip().lower()
    if CJK_RE.search(first):
        return first.strip()
    toks = first.split()
    return toks[-1].lower() if toks else ""


def parse_bib(text):
    entries = []
    for m in re.finditer(r"@(\w+)\s*\{\s*([^,]+)\s*,", text):
        etype, key = m.group(1).lower(), m.group(2).strip()
        i, depth, start = m.end(), 1, m.end()
        while i < len(text) and depth:
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
            i += 1
        body = text[start : i - 1]
        fields = {}
        for fm in re.finditer(r"(\w+)\s*=\s*", body):
            name = fm.group(1).lower()
            v = fm.end()
            if v < len(body) and body[v] == "{":
                d, j = 1, v + 1
                while j < len(body) and d:
                    if body[j] == "{":
                        d += 1
                    elif body[j] == "}":
                        d -= 1
                    j += 1
                fields[name] = body[v + 1 : j - 1]
            elif v < len(body) and body[v] == '"':
                j = body.find('"', v + 1)
                fields[name] = body[v + 1 : j]
            else:
                fm2 = re.match(r"[^,\n]+", body[v:])
                fields[name] = fm2.group(0).strip() if fm2 else ""
        raw = m.group(0) + body + "}"
        entries.append(
            {
                "id": key,
                "raw": " ".join(raw.split()),
                "doi": norm_doi(fields.get("doi", "")),
                "year": (fields.get("year") or "")[:4],
                "title": re.sub(r"[{}]", "", fields.get("title", "")),
                "surname": first_surname(fields.get("author", "")),
                "preprint": etype == "misc" and ("eprint" in fields or "arxiv" in raw.lower())
                or "arxiv" in (fields.get("journal", "") + fields.get("note", "")).lower(),
                "complete": bool(fields.get("journal") and fields.get("volume")),
            }
        )
    return entries


def find_duplicate_numbers(entries):
    """同一数字编号对应多条不同内容的条目 -> 编号冲突清单。"""
    by_id = {}
    for e in entries:
        by_id.setdefault(e["id"], []).append(e)
    conflicts = []
    for num_id, members in sorted(by_id.items(), key=lambda kv: kv[0]):
        texts = {norm_title(m["raw"]) for m in members}
        if len(members) > 1 and len(texts) > 1:
            conflicts.append(
                {
                    "id": num_id,
                    "count": len(members),
                    "entries": [m["raw"][:120] for m in members],
                    "reason": "同一编号对应多条不同条目（编号冲突，非重复文献）；"
                              "先修复编号再执行去重与合并，禁止按编号覆盖丢弃",
                }
            )
    return conflicts


def parse_lines(text):
    entries = []
    for line in text.splitlines():
        m = re.match(r"^\s*\[(\d+)\]\s*(.*)$", line)
        if not m:
            continue
        raw = m.group(2).strip()
        doi = DOI_RE.search(raw)
        year = YEAR_RE.search(raw)
        # 题名启发式：作者段（到第一个 ". "）之后到类型标识或刊名之前
        tmatch = re.search(r"\.\s*([^.[\]]+?)(?:\[[A-Z/]+\]|\.|$)", raw)
        title = tmatch.group(1) if tmatch else raw
        surname = re.split(r"[,，.]", raw)[0].strip().lower()
        entries.append(
            {
                "id": m.group(1),
                "raw": raw,
                "doi": norm_doi(doi.group(0)) if doi else "",
                "year": year.group(0) if year else "",
                "title": title.strip(),
                "surname": surname,
                "preprint": "arxiv" in raw.lower() or "预印本" in raw,
                "complete": bool(re.search(r"\d+\s*\(\s*\d+\s*\)\s*:", raw) or re.search(r"\d+\s*:\s*\d+", raw)),
            }
        )
    return entries


def pick_survivor(members):
    scored = sorted(members, key=lambda e: (e["preprint"], not e["complete"]))
    return scored[0]["id"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("refs")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    with open(args.refs, encoding="utf-8") as f:
        text = f.read()
    entries = parse_bib(text) if "@" in text else parse_lines(text)

    for e in entries:
        e["norm_title"] = norm_title(e["title"])

    parent = list(range(len(entries)))
    group_dois = [{e["doi"]} if e["doi"] else set() for e in entries]
    doi_conflicts = {}
    title_dois = {}
    for entry in entries:
        if entry["norm_title"] and entry["doi"]:
            title_dois.setdefault(entry["norm_title"], set()).add(entry["doi"])
    ambiguous_entries = {
        i: {"id": entry["id"], "title": entry["title"],
            "candidate_dois": sorted(title_dois[entry["norm_title"]]), "need_confirm": True}
        for i, entry in enumerate(entries)
        if not entry["doi"] and len(title_dois.get(entry["norm_title"], ())) > 1
    }

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b, label):
        ra, rb = find(a), find(b)
        if ra == rb:
            return True
        if a in ambiguous_entries or b in ambiguous_entries:
            return False
        combined = group_dois[ra] | group_dois[rb]
        if len(combined) > 1:
            pair = tuple(sorted((a, b)))
            doi_conflicts.setdefault(pair, {"a": entries[a]["id"], "b": entries[b]["id"],
                                           "basis": label, "dois": sorted(combined), "need_confirm": True})
            return False
        parent[ra] = rb
        group_dois[rb] = combined
        return True

    basis = {}
    # 判据 1、2：DOI / 规范化题名精确匹配
    for key, label in (("doi", "doi_exact"), ("norm_title", "title_exact")):
        seen = {}
        for i, e in enumerate(entries):
            v = e[key]
            if not v:
                continue
            if v in seen:
                if union(i, seen[v], label):
                    basis[tuple(sorted((i, seen[v])))] = label
            else:
                seen[v] = i

    # 判据 3 与防误合并
    distinct_pairs = []
    fuzzy = []
    for i in range(len(entries)):
        for j in range(i + 1, len(entries)):
            a, b = entries[i], entries[j]
            if find(i) == find(j):
                continue
            if not a["norm_title"] or not b["norm_title"]:
                continue
            ratio = difflib.SequenceMatcher(None, a["norm_title"], b["norm_title"]).ratio()
            same_sy = a["surname"] and a["surname"] == b["surname"] and a["year"] and a["year"] == b["year"]
            if same_sy and ratio >= 0.97:
                if union(i, j, "fuzzy_surname_year"):
                    basis[tuple(sorted((i, j)))] = "fuzzy_surname_year"
            elif same_sy and ratio >= 0.85:
                fuzzy.append({"a": a["id"], "b": b["id"], "similarity": round(ratio, 3),
                              "basis": "fuzzy_surname_year", "need_confirm": True})
            elif same_sy and ratio < 0.60:
                distinct_pairs.append({"a": a["id"], "b": b["id"], "similarity": round(ratio, 3),
                                       "reason": "同作者同年但题名差异显著，判定为不同文献，不合并"})

    groups_map = {}
    for i in range(len(entries)):
        groups_map.setdefault(find(i), []).append(i)

    groups = []
    for members in groups_map.values():
        if len(members) < 2:
            continue
        ms = [entries[k] for k in members]
        gb = sorted({v for k, v in basis.items() if k[0] in members and k[1] in members})
        groups.append(
            {
                "members": [{"id": e["id"], "title": e["title"], "year": e["year"],
                             "doi": e["doi"], "preprint": e["preprint"]} for e in ms],
                "basis": gb or ["fuzzy_surname_year"],
                "survivor": pick_survivor(ms),
                "need_confirm": not any(b in ("doi_exact", "title_exact") for b in gb),
            }
        )

    dup_conflicts = find_duplicate_numbers(entries)

    report = {
        "entry_count": len(entries),
        "groups": groups,
        "fuzzy_candidates_unmerged": fuzzy,
        "distinct_pairs": distinct_pairs,
        "conflicting_dois_unmerged": list(doi_conflicts.values()),
        "ambiguous_title_unmerged": list(ambiguous_entries.values()),
        "duplicate_number_conflicts": dup_conflicts,
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({"status": "ok", "groups": len(groups),
                      "need_confirm": len(fuzzy) + len(doi_conflicts) + len(ambiguous_entries),
                      "duplicate_number_conflicts": len(dup_conflicts)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
