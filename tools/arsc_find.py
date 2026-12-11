#!/usr/bin/env python3
"""按资源**名字**查 ID —— 版本升级后 ID 会重排, 名字不会。

为什么需要:
    品牌替换 (换图标/开屏 logo) 要按资源 ID 定位, 但作者每次发版都会插入新资源,
    导致 ID 整体漂移 (4.0.0 -> 4.4.0 就移了 1 位)。写死 ID 会替换到错误的图片上,
    而且不报错。所以每次构建都按名字现查。

用法:
    arsc_find.py <apk> mipmap/ic_launcher drawable/ic_icon ...
    带斜杠 = type/name 精确匹配; 不带斜杠 = 在所有类型里按名字找。
"""
import struct
import sys
import zipfile

RES_STRING_POOL = 0x0001
RES_TABLE = 0x0002
RES_TABLE_PACKAGE = 0x0200
RES_TABLE_TYPE = 0x0201


def u16(d, o):
    return struct.unpack_from("<H", d, o)[0]


def u32(d, o):
    return struct.unpack_from("<I", d, o)[0]


class Pool:
    def __init__(self, d, off):
        self.d, self.off = d, off
        self.count = u32(d, off + 8)
        self.utf8 = bool(u16(d, off + 16) & 0x100)
        self.strings_off = off + u16(d, off + 2)
        self.offsets = [u32(d, off + 28 + 4 * i) for i in range(self.count)]
        self._cache = {}

    def __getitem__(self, i):
        if i in self._cache:
            return self._cache[i]
        base = self.strings_off + self.offsets[i]
        d = self.d
        if self.utf8:
            # utf16_length (1~2 字节) 后是 byte-length (1~2 字节)
            n = d[base]
            base += 2 if n & 0x80 else 1
            n = d[base]
            base += 2 if n & 0x80 else 1
            end = d.index(b"\x00", base)
            s = d[base:end].decode("utf-8", "replace")
        else:
            n = u16(d, base)
            base += 2
            if n & 0x8000:
                base += 2
                n &= 0x7FFF
            s = d[base:base + n * 2].decode("utf-16-le", "replace")
        self._cache[i] = s
        return s


def resolve(apk_path):
    d = zipfile.ZipFile(apk_path).read("resources.arsc")
    if u16(d, 0) != RES_TABLE:
        raise SystemExit("不是 resources.arsc")
    out = {}
    pos = u16(d, 2)
    while pos + 8 <= len(d):
        ctype = u16(d, pos)
        hsize = u16(d, pos + 2)
        csize = u32(d, pos + 4)
        if csize == 0:
            break
        if ctype == RES_TABLE_PACKAGE:
            pid = u32(d, pos + 8)
            tpool = Pool(d, pos + u32(d, pos + 268))
            kpool = Pool(d, pos + u32(d, pos + 276))
            p = pos + hsize
            while p + 8 <= pos + csize:
                t2 = u16(d, p)
                h2 = u16(d, p + 2)
                c2 = u32(d, p + 4)
                if c2 == 0:
                    break
                if t2 == RES_TABLE_TYPE:
                    tid = d[p + 8]
                    flags = d[p + 9]
                    ecount = u32(d, p + 12)
                    ebase = u32(d, p + 16)      # 相对 chunk 起点
                    cfg_size = u32(d, p + 20)
                    cfg = d[p + 20:p + 20 + cfg_size].hex()
                    tname = tpool[tid - 1]
                    off_array = p + h2
                    sparse = bool(flags & 0x01)     # FLAG_SPARSE
                    off16 = bool(flags & 0x02)      # FLAG_OFFSET16
                    for i in range(ecount):
                        if sparse:
                            # 每项是 (资源id低16位:u16, 偏移:u16)
                            q = off_array + 4 * i
                            if q + 4 > len(d):
                                break
                            idx, entry_off = struct.unpack_from("<HH", d, q)
                        else:
                            q = off_array + (2 if off16 else 4) * i
                            if q + (2 if off16 else 4) > len(d):
                                break
                            if off16:
                                v = u16(d, q)
                                if v == 0xFFFF:
                                    continue
                                idx, entry_off = i, v * 4
                            else:
                                v = u32(d, q)
                                if v == 0xFFFFFFFF:
                                    continue
                                idx, entry_off = i, v
                        ent = p + ebase + entry_off
                        if ent + 8 > len(d):
                            continue
                        key_idx = u32(d, ent) >> 16
                        if key_idx >= kpool.count:
                            continue
                        kname = kpool[key_idx]
                        rid = (pid << 24) | (tid << 16) | idx
                        out.setdefault((tname, kname), []).append((rid, cfg))
                p += c2
        pos += csize
    return out


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    table = resolve(sys.argv[1])
    for want in sys.argv[2:]:
        if "/" in want:
            t, n = want.split("/", 1)
            hits = table.get((t, n), [])
        else:
            hits = [(rid, cfg) for (t, n), v in table.items() if n == want for rid, cfg in v]
        if not hits:
            print(f"  {want:34} ★ 没找到")
            continue
        ids = sorted({h[0] for h in hits})
        extra = f"  (+{len(ids)-1} 个变体)" if len(ids) > 1 else ""
        print(f"  {want:34} 0x{ids[0]:08x}{extra}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
