#!/usr/bin/env python3
"""闭包统计 —— 只算不删: 从"App 自己的类"出发, 有多少广告 SDK 类是被真正需要到的。

回答的问题:
    删掉广告 SDK 目录后, 有没有可能再删一部分"其实没被 App 用到"的 SDK 类?
    也就是: 从 受保护类(com/example/ + Lo/) 做传递闭包, 看能碰到多少 SDK 类。

判定:
    reachable  = 从受保护类出发沿引用能到达的类  -> 必须保留 (删了会悬空)
    unreachable = SDK 里没人引用的           -> 可以删

用法:
    closure_stats.py --root <smali 根目录> [--root ...]
"""
import argparse
import re
import sys
from pathlib import Path

ANY_REF = re.compile(r"L[A-Za-z0-9_$/]+;")
PROTECT = ("Lcom/example/", "Lo/")

AD_PREFIXES = (
    "Lcom/byazt/", "Lcom/kwad/", "Lcom/kwai/", "Lcom/kuaishou/",
    "Lcom/beizi/", "Lcom/mobads/", "Lcom/octopus/", "Lcom/bytedance/",
    "Lcom/bykv/", "Lcom/qq/e/", "Lcom/baidu/mobads/", "Lcom/baidu/mobstat/",
    "Lcom/hj/",
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", action="append", required=True)
    a = ap.parse_args()

    have = {}      # class -> refs
    text = {}
    for r in a.root:
        base = Path(r)
        for f in base.rglob("*.smali"):
            rel = f.relative_to(base).as_posix()[:-6]
            cls = "L" + rel + ";"
            have[cls] = None
            text[cls] = str(f)

    print(f"总类数: {len(have)}")
    prot = [c for c in have if c.startswith(PROTECT)]
    print(f"受保护类 (com/example/ + Lo/): {len(prot)}")
    ad = [c for c in have if c.startswith(AD_PREFIXES)]
    print(f"广告 SDK 类: {len(ad)}")

    # 建立 类 -> 引用 的映射 (扫文本)
    refs = {}
    for c, path in text.items():
        try:
            t = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            refs[c] = set()
            continue
        refs[c] = {r for r in ANY_REF.findall(t) if r in have}

    # 从受保护类做 BFS
    from collections import deque
    seen = set()
    q = deque(c for c in prot if c in have)
    seen.update(q)
    while q:
        c = q.popleft()
        for r in refs.get(c, ()):
            if r not in seen:
                seen.add(r)
                q.append(r)

    reach = [c for c in ad if c in seen]
    unreach = [c for c in ad if c not in seen]
    print()
    print(f"从受保护类可达的广告类: {len(reach)}")
    print(f"可达不到(可删)的广告类: {len(unreach)}")
    if ad:
        print(f"可删占比: {len(unreach) * 100 // len(ad)}%")

    # 估算: 每个 smali 文件平均字节
    sizes = {c: Path(p).stat().st_size for c, p in text.items() if Path(p).exists()}
    avg = sum(sizes.values()) // max(1, len(sizes))
    print(f"可删类的 smali 体积约: {len(unreach) * avg / 1048576:.1f} MB (按均 {avg} B/类 估)")
    print()
    print("可删广告类 前 15 个包:")
    from collections import Counter
    c = Counter(x.split("/")[1] + "/" + (x.split("/")[2] if x.count("/") > 2 else "") for x in unreach)
    for k, v in c.most_common(15):
        print(f"   {k:28} {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
