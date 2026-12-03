#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""format_gbt7714.py — BibTeX / RIS → GB/T 7714—2015（顺序编码制）著录条目。

用法:
  python3 format_gbt7714.py <refs.bib|refs.ris> --out refs.md [--start 1]

规则要点（详见 references/gbt7714-templates.md）:
  - 期刊 [J]：作者. 题名[J]. 刊名, 年, 卷(期): 起页-止页.
  - 专著 [M]、会议 [C]、学位论文 [D]、报告 [R]、电子资源 [EB/OL]（含 arXiv 预印本）。
  - 西文作者：姓全大写 + 名缩写（无缩写点）；中文作者：姓名照录。
  - 超过 3 名作者：取前 3 名，后接 ", 等"（中文文献）或 ", et al"（西文文献）。
  - DOI 以 "DOI: xxx." 附于条末；缺失字段不补造，记入 warnings。
输出: 每行一条 "[n] ..."，附 stderr 警告清单。
"""
import argparse
import json
import re
import sys

CJK_RE = re.compile(r"[一-鿿]")


def is_cjk(s):
    return bool(CJK_RE.search(s or ""))


def fmt_author_name(name):
    """单个 BibTeX 名字 → GB/T 形式。"""
    name = re.sub(r"[{}]", "", name).strip()
    if not name:
        return ""
    if is_cjk(name):
        return name.replace(" ", "")
    if "," in name:
        last, first = name.split(",", 1)
    else:
        toks = name.split()
        last, first = toks[-1], " ".join(toks[:-1])
    initials = " ".join(w[0].upper() for w in re.split(r"[.\-\s]+", first.strip()) if w and w[0].isalpha())
    return (last.strip().upper() + (" " + initials if initials else "")).strip()


def fmt_authors(author_field, ris_list=None):
    if ris_list is not None:
        names = [fmt_author_name(a) for a in ris_list]
    else:
        names = [fmt_author_name(a) for a in re.split(r"\s+and\s+", author_field or "")]
    names = [n for n in names if n]
    if not names:
        return "", False
    cjk = any(is_cjk(n) for n in names)
    if len(names) > 3:
        tail = "等" if cjk else "et al"
        return ", ".join(names[:3]) + ", " + tail, cjk
    return ", ".join(names), cjk


def clean(v):
    return re.sub(r"\s+", " ", re.sub(r"[{}]", "", v or "")).strip().rstrip(".")


def fmt_pages(f):
    sp, ep = clean(f.get("sp", "")), clean(f.get("ep", ""))
    if sp and ep:
        return sp + "-" + ep
    p = clean(f.get("pages", "")).replace("--", "-")
    return p


def format_entry(etype, f, warnings, key):
    authors, _ = fmt_authors(f.get("author", ""), ris_list=f.get("_ris_au"))
    title = clean(f.get("title"))
    year = clean(f.get("year") or f.get("py") or f.get("y1"))[:4]
    doi = clean(f.get("doi"))
    journal = clean(f.get("journal") or f.get("jo") or f.get("jf"))
    volume = clean(f.get("volume") or f.get("vl"))
    issue = clean(f.get("issue") or f.get("number") or f.get("is"))
    pages = fmt_pages(f)
    publisher = clean(f.get("publisher") or f.get("pb"))
    address = clean(f.get("address") or f.get("cy"))
    booktitle = clean(f.get("booktitle") or f.get("t2"))
    url = clean(f.get("url") or f.get("ur"))
    eprint = clean(f.get("eprint"))

    def need(field, label):
        if not field:
            warnings.append("%s: 缺少%s，按 GB/T 7714 该字段应补" % (key, label))
        return field

    a = (authors + ". ") if authors else ""
    tail = (" DOI: " + doi + ".") if doi else ""

    if etype in ("article", "jour") or (etype == "misc" and journal):
        need(journal, "刊名"); need(year, "年")
        vi = volume + ("(%s)" % issue if issue else "")
        body = ", ".join(x for x in (journal, year, vi) if x)
        if pages:
            body += ": " + pages
        return "%s%s[J]. %s.%s" % (a, title, body, tail)
    if etype in ("book",):
        need(publisher, "出版者"); need(year, "年")
        pub = ", ".join(x for x in (("%s: %s" % (address, publisher)) if address or publisher else "", year) if x)
        return "%s%s[M]. %s.%s" % (a, title, pub, tail)
    if etype in ("inproceedings", "conference", "conf"):
        need(booktitle, "论文集名")
        pub = ", ".join(x for x in (("%s: %s" % (address, publisher)) if address or publisher else "", year) if x)
        s = "%s%s[C]//%s. %s" % (a, title, booktitle, pub)
        if pages:
            s += ": " + pages
        return s + "." + tail
    if etype in ("phdthesis", "mastersthesis", "thesis", "dissertation"):
        school = clean(f.get("school"))
        loc = ", ".join(x for x in (address, school, year) if x)
        return "%s%s[D]. %s.%s" % (a, title, loc, tail)
    if etype in ("techreport", "report"):
        inst = clean(f.get("institution"))
        loc = ", ".join(x for x in (address, inst, year) if x)
        return "%s%s[R]. %s.%s" % (a, title, loc, tail)
    # 电子资源 / arXiv 预印本 [EB/OL]
    if eprint and not url:
        url = "https://arxiv.org/abs/" + eprint
    need(url, "URL")
    date = ("(%s)" % year) if year else ""
    return "%s%s[EB/OL]. %s. %s.%s" % (a, title, date, url, tail)


def parse_bib(text):
    out = []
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
        pos = 0
        for fm in re.finditer(r"(\w+)\s*=\s*", body):
            name, v = fm.group(1).lower(), fm.end()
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
        out.append((etype, key, fields))
    return out


def parse_ris(text):
    out = []
    rec = {}
    tagmap = {"TY": "_ty", "TI": "title", "T1": "title", "JO": "journal", "JF": "journal",
              "JA": "journal", "PY": "year", "Y1": "year", "VL": "volume", "IS": "issue",
              "SP": "sp", "EP": "ep", "DO": "doi", "UR": "url", "PB": "publisher",
              "CY": "address", "T2": "booktitle", "SN": "isbn"}
    for line in text.splitlines():
        m = re.match(r"^([A-Z0-9]{2})\s+-\s+(.*)$", line)
        if not m:
            continue
        tag, val = m.group(1), m.group(2).strip()
        if tag == "TY":
            rec = {"_ris_au": []}
        elif tag == "ER":
            if rec:
                ty = rec.pop("_ty", "jour").lower()
                out.append((ty, "ris%d" % len(out), rec))
            rec = {}
        elif tag == "AU":
            rec.setdefault("_ris_au", []).append(val)
        elif tag in tagmap:
            rec[tagmap[tag]] = val
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("refs")
    ap.add_argument("--out", required=True)
    ap.add_argument("--start", type=int, default=1)
    args = ap.parse_args()

    with open(args.refs, encoding="utf-8") as f:
        text = f.read()
    parsed = parse_ris(text) if re.search(r"^TY\s+-", text, re.M) else parse_bib(text)

    lines, allwarn = [], []
    for k, (etype, key, fields) in enumerate(parsed):
        warnings = []
        entry = format_entry(etype, fields, warnings, key)
        lines.append("[%d] %s" % (args.start + k, entry))
        allwarn.extend(warnings)

    with open(args.out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    for w in allwarn:
        print("WARN: " + w, file=sys.stderr)
    print(json.dumps({"status": "ok", "entries": len(lines), "warnings": len(allwarn)},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
