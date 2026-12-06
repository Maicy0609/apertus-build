#!/usr/bin/env python3
"""Apertus 4.4.0 去变现补丁。

4.4.0 是作者的 Kotlin 重写版, 包名从 com.zhiyin 换成 com.example.newtoolbox,
类名方法名**全部可读**, 所以补丁不再需要以前那套"按字节码特征猜锚点"的做法,
直接按类名 + 方法名整体替换即可。

本脚本打两个补丁:
  #1 EffectiveAdPolicy.isReadyToServe() -> 恒 false
     这是"要不要看广告"的唯一判定。全库只有 4 个调用点
     (requiresToolAd 内部 / AppAdManager 两处 / vm5 一处),
     返回 false 会同时让 工具门禁 + 每日解锁弹层 + 开屏广告 失效。
  #3 AppAdManager.initSdkIfNeeded(...) -> 直接返回
     不初始化 HJAdsSdk, 广告位不会加载, 也就不会联网请求广告。

用法:
    apply440.py <smali 根目录> [...]
"""
import argparse
import re
import sys
from pathlib import Path

# ---------------------------------------------------------------- 补丁定义
PATCHES = [
    dict(
        name="#1 广告策略恒为不可用 (EffectiveAdPolicy.isReadyToServe)",
        file="com/example/newtoolbox/data/config/EffectiveAdPolicy.smali",
        method="isReadyToServe()Z",
        body=""".method public final isReadyToServe()Z
    .registers 2

    const/4 v0, 0x0

    return v0
.end method""",
    ),
    dict(
        name="#3 广告 SDK 拿不到 appId (AppAdManager.initSdkIfNeeded)",
        file="com/example/newtoolbox/data/ad/AppAdManager.smali",
        method="initSdkIfNeeded(Landroid/content/Context;Ljava/lang/String;Z)V",
        # 不能直接 return-void: 调用方紧接着要读 SDK 状态, 掐掉初始化会 NPE 闪退 (实测)。
        # 这里只把 appId 参数置空, 原方法体照常执行 —— 它内部本来就有 p2.length() 的
        # 判空分支, 空 appId 会自己走"不初始化"路径, 状态机保持完整。
        inject='''const-string p2, ""
''',
    ),
]


def find_method(lines, sig):
    """按签名定位方法块, 返回 [start, end) 下标."""
    head = ".method"
    for i, l in enumerate(lines):
        if l.startswith(head) and l.rstrip().endswith(sig):
            for j in range(i, len(lines)):
                if lines[j].startswith(".end method"):
                    return i, j + 1
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("roots", nargs="+", help="smali 树根目录")
    ap.add_argument("--only", default="all",
                    choices=["all", "policy", "sdk"],
                    help="只打指定补丁: policy=#1 广告策略, sdk=#3 SDK 初始化")
    ap.add_argument("--strict", action="store_true", help="有补丁未命中则失败")
    ap.add_argument("--touched-out", type=Path, help="写出改动过的文件路径")
    a = ap.parse_args()

    roots = [Path(r) for r in a.roots]
    missed, touched = [], []

    want = {"policy": ["#1"], "sdk": ["#3"], "all": ["#1", "#3"]}[a.only]
    for p in PATCHES:
        if not any(p["name"].startswith(w) for w in want):
            continue
        target = None
        for r in roots:
            f = r / p["file"]
            if f.exists():
                target = f
                break
        if target is None:
            missed.append(p["name"] + " (找不到类文件)")
            print(f"MISS  {p['name']}")
            continue

        lines = target.read_text(encoding="utf-8").split("\n")
        span = find_method(lines, p["method"])
        if span is None:
            missed.append(p["name"] + " (找不到方法)")
            print(f"MISS  {p['name']}")
            continue

        s, e = span
        if p.get("inject"):
            # 在 .registers 行之后插入
            reg = next(k for k in range(s, e) if lines[k].strip().startswith(".registers"))
            lines[reg + 1:reg + 1] = p["inject"].rstrip("\n").split("\n")
        else:
            lines[s:e] = p["body"].split("\n")
        target.write_text("\n".join(lines), encoding="utf-8")
        touched.append(str(target.resolve()))
        print(f"OK    {p['name']} -> {p['file']}")

    if a.touched_out:
        a.touched_out.write_text("\n".join(touched) + "\n", encoding="utf-8")

    if missed:
        print(f"\n★ {len(missed)} 个补丁未命中:")
        for m in missed:
            print("   - " + m)
        if a.strict:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
