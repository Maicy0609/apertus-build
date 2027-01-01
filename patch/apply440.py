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
        name="#1 广告策略恒为不可用",
        candidates=[
            # 4.4.x / 4.5.x: 未混淆, 类名可读
            ("com/example/newtoolbox/data/config/EffectiveAdPolicy.smali", "isReadyToServe()Z"),
            # 4.6.0: 作者对自己的代码开了 R8, 策略类被改名成 o/fr3,
            # isReadyToServe -> b() (a() 是"是否要弹全局门禁", 它内部先调 b())
            ("o/fr3.smali", "b()Z"),
            # 4.7.0: 又换了一批 R8 短名 (策略类 fr3 -> jm4)
            ("o/jm4.smali", "b()Z"),
            # 4.8.0: 又一轮 R8 改名 (策略类 jm4 -> a65, 判定方法 b -> c)
            ("o/a65.smali", "c()Z"),
        ],
        body=""".method public final %SIG%
    .registers 2

    const/4 v0, 0x0

    return v0
.end method""",
    ),
    dict(
        name="#3 广告 SDK 拿不到 appId",
        candidates=[
            ("com/example/newtoolbox/data/ad/AppAdManager.smali",
             "initSdkIfNeeded(Landroid/content/Context;Ljava/lang/String;Z)V"),
            # 4.6.0: AppAdManager -> o/nr, initSdkIfNeeded -> k(Context,String)
            ("o/nr.smali", "k(Landroid/content/Context;Ljava/lang/String;)V"),
            # 4.7.0: 广告管理类 nr -> ht, 初始化方法 k -> l
            ("o/ht.smali", "l(Landroid/content/Context;Ljava/lang/String;)V"),
            # 4.8.0: 广告管理 ht -> zt, 初始化 l -> m
            ("o/zt.smali", "m(Landroid/content/Context;Ljava/lang/String;)V"),
        ],
        # 不能 return-void: 调用方紧接着要读 SDK 状态, 掐掉会 NPE 闪退 (实测)。
        # 只把 appId 置空, 原方法体的判空分支会自己走"不初始化"路径。
        inject='const-string p1, ""',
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
        target = span = None
        # 按候选顺序找第一个"文件在且方法在"的
        for rel, sig in p["candidates"]:
            for r in roots:
                f = r / rel
                if not f.exists():
                    continue
                ln = f.read_text(encoding="utf-8").split("\n")
                sp = find_method(ln, sig)
                if sp:
                    target, span, lines = f, sp, ln
                    break
            if target:
                break
        if target is None:
            missed.append(p["name"] + " (所有候选都没命中)")
            print(f"MISS  {p['name']}")
            continue

        s, e = span
        if p.get("inject"):
            # 在 .registers 行之后插入
            reg = next(k for k in range(s, e) if lines[k].strip().startswith(".registers"))
            lines[reg + 1:reg + 1] = p["inject"].rstrip("\n").split("\n")
        else:
            lines[s:e] = p["body"].replace("%SIG%", sig).split("\n")
        target.write_text("\n".join(lines), encoding="utf-8")
        touched.append(str(target.resolve()))
        print(f"OK    {p['name']} -> {target.name} ({target.parent.name})")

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
