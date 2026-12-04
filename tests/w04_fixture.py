# -*- coding: utf-8 -*-
"""writing-04 回归夹具：乱序引用 + 范围引用 + 同DOI重复 + 同题名不同DOI
+ 预印本/正式版 + 参考文献后的附录。

结构要点：
  * 正文首次出现顺序为 [3] [1] [2-4] [5] [6] [8] [7]，用于验证重排；
  * [5] 是 [6] 的 arXiv 预印本（同题名，[6] 有 DOI），应合并并回链；
  * [7] 与 [8] 题名相同但 DOI 不同（不同工作），必须保持两条；
  * 附录在参考文献之后且含引用，用于验证附录编号同步。
"""

BODY = """# 整理流程回归夹具

研究甲报告了认证效率的显著提升[3]。研究乙提供了界面钝化的实验证据[1]。
三类方法的综述性比较见[2-4]。预印本结果[5]与其正式发表版本[6]结论一致。
同名但属不同工作的一篇[8]与另一篇[7]不可混同。

## 参考文献

[1] Smith J, Wang L. Interface passivation in perovskite solar cells[J]. Nat Energy, 2023, 8(4): 345-356. DOI: 10.1038/s41560-023-00001-x.
[2] 陈明, 李华. 溶剂工程调控钙钛矿结晶[J]. 物理学报, 2022, 71(10): 108801.
[3] Kim H, Park S. Certified efficiency of single-junction perovskite cells[J]. Joule, 2024, 8(2): 210-225. DOI: 10.1016/j.joule.2024.00002.
[4] Lee M, Choi J. Tandem perovskite-silicon architectures[C]. Proc IEEE PVSC, 2024: 100-105.
[5] Zhang W, Liu Y, Chen X, et al. Machine learning screening of hole transport materials[EB/OL]. (2024-03-01). https://arxiv.org/abs/2403.01234.
[6] Zhang W, Liu Y, Chen X, et al. Machine learning screening of hole transport materials[J]. Adv Funct Mater, 2024, 34(30): 2400123. DOI: 10.1002/adfm.202400123.
[7] Doe A. Quantum dots for photovoltaics[J]. Nano Lett, 2021, 21(5): 100-110. DOI: 10.1021/nl.2021.00007.
[8] Doe A. Quantum dots for photovoltaics[J]. ACS Nano, 2022, 16(1): 50-60. DOI: 10.1021/acsnano.2022.00008.

## 附录

附录补充实验细节[2]，并再次引用正式版本[6]。
"""


def build_manuscript(path, dangling=False, duplicate_numbers=False):
    """写出夹具稿件。dangling=True 追加悬空引用 [9]；
    duplicate_numbers=True 把条目 [4] 误编为第二个 [3]。"""
    text = BODY
    if duplicate_numbers:
        text = text.replace(
            "[4] Lee M, Choi J. Tandem perovskite-silicon architectures[C]",
            "[3] Lee M, Choi J. Tandem perovskite-silicon architectures[C]")
    if dangling:
        text = text.replace("不可混同。", "不可混同[9]。")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def extract_refs(manuscript_path, refs_path):
    """抽出参考文献节（不含标题与附录）为独立列表文件，供 dedup.py 使用。"""
    with open(manuscript_path, encoding="utf-8") as fh:
        text = fh.read()
    refs = text.split("## 参考文献", 1)[1].split("## 附录", 1)[0].strip()
    with open(refs_path, "w", encoding="utf-8") as fh:
        fh.write(refs + "\n")
    return refs_path
