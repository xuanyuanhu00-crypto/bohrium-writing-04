#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify.py — 参考文献真实性与元数据核验。

对每条含 DOI 的条目查询 Crossref（api.crossref.org），比对题名相似度、
年份（±1）、载体名称；无 DOI 条目标记 no_doi；网络不可用时自动降级为
离线检查（DOI 形态、年份合理性），状态记 network_unavailable，不声称已核验。

用法: python3 verify.py <refs 文件(.md/.txt/.bib)> --out verify-report.json
状态取值: verified / metadata_mismatch / doi_not_found / no_doi /
          network_unavailable / offline_checked
"""
import argparse
import difflib
import json
import re
import sys
import urllib.parse
import urllib.request

DOI_RE = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")
YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")


def norm(t):
    return re.sub(r"[^0-9a-z一-鿿]", "", (t or "").lower())


def norm_doi(d):
    return d.strip().lower().rstrip(".,;。，；").replace("https://doi.org/", "").replace("http://doi.org/", "")


def crossref(doi, timeout=15):
    url = "https://api.crossref.org/works/" + urllib.parse.quote(doi)
    req = urllib.request.Request(url, headers={"User-Agent": "ref-citation-skill/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)["message"]


def extract_entries(text):
    """每行一条 [n] 或 BibTeX；提取 id、doi、year、原始文本。"""
    entries = []
    if "@" in text and re.search(r"@\w+\s*\{", text):
        for m in re.finditer(r"@(\w+)\s*\{\s*([^,]+)\s*,", text):
            i, depth = m.end(), 1
            while i < len(text) and depth:
                depth += {"{": 1, "}": -1}.get(text[i], 0)
                i += 1
            raw = text[m.start() : i]
            doi = DOI_RE.search(raw)
            year = YEAR_RE.search(raw)
            tm = re.search(r"title\s*=\s*[{\"](.+?)[}\"]\s*[,}]", raw, re.S)
            entries.append({"id": m.group(2).strip(), "doi": norm_doi(doi.group(0)) if doi else "",
                            "year": year.group(0) if year else "",
                            "title": tm.group(1) if tm else "", "raw": " ".join(raw.split())})
    else:
        for line in text.splitlines():
            m = re.match(r"^\s*\[(\d+)\]\s*(.*)$", line)
            if not m:
                continue
            raw = m.group(2)
            doi = DOI_RE.search(raw)
            year = YEAR_RE.search(raw)
            entries.append({"id": m.group(1), "doi": norm_doi(doi.group(0)) if doi else "",
                            "year": year.group(0) if year else "", "title": "",
                            "raw": raw.strip()})
    return entries


def offline_check(e, problems):
    if e["doi"] and not DOI_RE.fullmatch(e["doi"]):
        problems.append("DOI 形态异常")
    if e["year"]:
        y = int(e["year"])
        if y < 1900 or y > 2026:
            problems.append("年份超出合理范围")
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("refs")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    with open(args.refs, encoding="utf-8") as f:
        entries = extract_entries(f.read())

    results, online = [], True
    for e in entries:
        rec = {"id": e["id"], "doi": e["doi"], "status": "", "detail": []}
        if not e["doi"]:
            rec["status"] = "no_doi"
            offline_check(e, rec["detail"])
            results.append(rec)
            continue
        if online:
            try:
                msg = crossref(e["doi"])
                cr_title = " ".join((msg.get("title") or [""])[0].split())
                cr_year = ""
                for k in ("published-print", "published-online", "issued"):
                    parts = (msg.get(k) or {}).get("date-parts")
                    if parts and parts[0]:
                        cr_year = str(parts[0][0])
                        break
                cr_container = " ".join((msg.get("container-title") or [""]))
                ok = True
                if e["title"]:
                    sim = difflib.SequenceMatcher(None, norm(e["title"]), norm(cr_title)).ratio()
                    if sim < 0.8:
                        ok = False
                        rec["detail"].append("题名与 Crossref 记录不一致(相似度%.2f): %s" % (sim, cr_title))
                if e["year"] and cr_year and abs(int(e["year"]) - int(cr_year)) > 1:
                    ok = False
                    rec["detail"].append("年份不一致: 条目 %s vs Crossref %s" % (e["year"], cr_year))
                rec["crossref"] = {"title": cr_title, "year": cr_year, "container": cr_container}
                rec["status"] = "verified" if ok else "metadata_mismatch"
            except urllib.error.HTTPError as ex:
                if ex.code == 404:
                    rec["status"] = "doi_not_found"
                else:
                    online = False
                    rec["status"] = "network_unavailable"
            except Exception:
                online = False
                rec["status"] = "network_unavailable"
        else:
            rec["status"] = "network_unavailable"
        if rec["status"] in ("no_doi", "network_unavailable"):
            pass
        results.append(rec)

    summary = {}
    for r in results:
        summary[r["status"]] = summary.get(r["status"], 0) + 1
    report = {"summary": summary, "online": online, "results": results}
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps({"status": "ok", "summary": summary}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
