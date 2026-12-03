# 最小调用示例输出（**示意，非正式案例结果**）

输入：`example-input.md`（正文引用编号乱序 3,1,5,2；文献库含预印本/正式版重复对 [5][6] 与未引用条目 [7]）、`example-refs.bib`。

## 1. 去重（scripts/dedup.py）

```json
{"groups": [{"members": ["zhang2024arxiv", "zhang2024afm"], "basis": ["title_exact"],
             "survivor": "zhang2024afm", "need_confirm": false}]}
```

合并依据：规范化题名一致，保留正式发表版（有刊名、卷期页、DOI）。正文 [5] 改指正式版。

## 2. 编号重排（scripts/renumber.py）

old→new 映射：`{3→1, 1→2, 5→3, 2→4, 6→5, 7→6}`；报告 `uncited_entries: [6, 7]`。

改写后正文（摘录）：

> 钙钛矿太阳能电池的效率近年快速提升，单结器件认证效率已超过 26%[1]。界面钝化被证明可以显著抑制非辐射复合[2]。已有研究通过机器学习筛选空穴传输材料，将器件稳定性提高了约 40%[3]。此外，溶剂工程同样影响结晶质量[4]。

## 3. 格式转换（scripts/format_gbt7714.py，BibTeX → GB/T 7714—2015）

```
[1] SMITH J, WANG L. Interface passivation in perovskite solar cells[J]. Nature Energy, 2023, 8(4): 345-356. DOI: 10.1038/s41560-023-00001-x.
[3] ZHANG W, LIU Y, CHEN X, et al. Machine learning screening of hole transport materials[J]. Advanced Functional Materials, 2024, 34(30): 2400123. DOI: 10.1002/adfm.202400123.
[4] LEE M, CHOI J. Tandem perovskite-silicon architectures[C]//Proceedings of the IEEE PVSC. 2024: 100-105.
```

## 4. 来源核验（scripts/verify.py）

```json
{"summary": {"doi_not_found": 2, "no_doi": 2}}
```

两条示例 DOI 为虚构值，Crossref 返回 404，正确检出 `doi_not_found`；无 DOI 条目标记 `no_doi` 转入离线检查。

## 5. 复现命令

```bash
python3 $SKILL_DIR/scripts/dedup.py example-refs.bib --out dedup.json
python3 $SKILL_DIR/scripts/renumber.py --manuscript example-input.md --out-dir out
python3 $SKILL_DIR/scripts/format_gbt7714.py example-refs.bib --out refs.md
python3 $SKILL_DIR/scripts/verify.py refs.md --out verify.json
```
