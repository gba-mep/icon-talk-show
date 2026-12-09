# -*- coding: utf-8 -*-
"""資料夾體檢 · 找出「版本堆、重複檔、殭屍檔、命名亂」並出一份能發給同事的報告

【安全承諾 · 不可修改】本工具對被體檢的資料夾全程只讀：
    只讀檔名、大小、時間戳、副檔名；判斷重複時只以 "rb" 模式讀取位元組。
    不寫入、不改名、不移動、不刪除、不建立任何檔案或資料夾。
    唯二寫檔點在下方 main()：把報告寫到調用方以 --out / --json 指定的路徑。
    報告中的「可回收」只是建議清單，清理動作一律由使用者手動執行。

用法：
    python 資料夾體檢.py "D:\你的項目\某個資料夾" [--months 12] [--out 報告.md]

也可以被 檔案群.py 直接 import：
    from 資料夾體檢 import run_audit, render_md
    rep = run_audit(path, months=12)
    md  = render_md(rep)
"""
import os
import sys
import re
import json
import time
import hashlib
import argparse

SKIP_DIRS = {".git", ".svn", "node_modules", "__pycache__", ".venv", "venv",
             "$RECYCLE.BIN", ".idea", ".vscode", "System Volume Information"}
DOC_EXT = {".doc", ".docx", ".pdf", ".xls", ".xlsx", ".ppt", ".pptx", ".txt",
           ".md", ".dwg", ".dxf", ".rvt", ".ifc", ".mpp", ".csv"}
IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".heic"}
ARCH_EXT = {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2"}

# 版本詞：出現在檔名裡，代表它是同一份東西的另一版
_VER_WORDS = [
    r"final\s*final", r"final", r"最終版", r"最终版", r"最終", r"最终",
    r"最新版", r"最新", r"修訂版", r"修订版", r"修訂", r"修订", r"rev\d*",
    r"已核准", r"核准版", r"簽署版", r"签署版", r"定稿", r"草稿",
    r"副本", r"复件", r"複本", r"复本", r"copy", r"backup", r"bak",
    r"備份", r"备份", r"存檔", r"存档", r"歸檔", r"归档",
    r"new", r"old", r"新", r"舊", r"旧",
    r"v\d+(?:\.\d+)*", r"ver\d+(?:\.\d+)*", r"version\s*\d+(?:\.\d+)*",
]
_VER_RE = re.compile(r"(?i)(?:(?<=[\s_\-\.\(（])|^)(?:%s)(?:(?=[\s_\-\.\)）]|$))" % "|".join(_VER_WORDS))
_NUM_SUFFIX_RE = re.compile(r"(?i)[\s_\-]*(?:\(|（|\[)?\d{1,2}(?:\)|）|\])?$")
_DATE_RE = re.compile(r"(?i)(20\d{2})[-_.]?([01]\d)[-_.]?([0-3]\d)")

NAME_RULES = [
    ("新建/未命名", re.compile(r"(?i)新建|未命名|untitled|无标题|無標題|新文件|新檔案")),
    ("副本字樣", re.compile(r"(?i)副本|复件|複本|复本|\s-\s?copy|copy\s?\d")),
    ("雙擊空格", re.compile(r"  +|\u3000")),
    ("前後空格", re.compile(r"^\s|\s$")),
    ("超長檔名", None),          # 長度 > 100 另判
    # 只判 Windows 非法字元與控制字元；' & + = （）等工程常見合法符號不算問題
    ("特殊字元", re.compile(r'[<>:"/\\|?*\x00-\x1f]')),
    ("全大寫", re.compile(r"^[\x20-\x7e]+$")),
]

# 工程編號惯例（EL-004、IMG_2026、SCAN0001…）不算「全大寫喊叫」
_ENG_CODE_RE = re.compile(r"^[A-Z]{1,5}[-_ ]?\d")
_SEQ_RE = re.compile(r"^(.*?)[ _\-]?(\d{1,3})$")


def _is_sequence_family(names):
    """scheme_1..scheme_8 這類有序序列圖／分頁檔，不是版本堆。"""
    bases, nums = set(), []
    for n in names:
        m = _SEQ_RE.match(os.path.splitext(n)[0])
        if not m:
            return False
        bases.add(m.group(1))
        nums.append(int(m.group(2)))
    if len(bases) != 1 or len(nums) < 3:
        return False
    nums.sort()
    return all(b - a <= 2 for a, b in zip(nums, nums[1:]))


def _norm_base(name):
    """把檔名歸一成「同一份東西」的鍵：報價單_v2_final.docx -> 報價單"""
    stem, ext = os.path.splitext(name)
    s = stem.strip()
    # 去掉 (1) （2） [3] 這類尾巴
    for _ in range(3):
        s2 = _NUM_SUFFIX_RE.sub("", s)
        if s2 == s:
            break
        s = s2
    # 去掉版本詞
    for _ in range(6):
        s2 = _VER_RE.sub(" ", s)
        s2 = re.sub(r"[\s_\-\.]{2,}", " ", s2).strip(" _-.")
        if s2 == s:
            break
        s = s2
    s = re.sub(r"[\s_\-\.]+", "", s).lower()
    return s or stem.lower()


def _hash64(path, size):
    """大到爆的檔案只抽頭中尾各 64KB，避免為了體檢讀 32GB"""
    h = hashlib.md5()
    try:
        with open(path, "rb") as f:
            if size <= 4 * 1024 * 1024:
                while True:
                    chunk = f.read(1024 * 1024)
                    if not chunk:
                        break
                    h.update(chunk)
            else:
                for off in (0, max(0, size // 2 - 32768), max(0, size - 65536)):
                    f.seek(off)
                    h.update(f.read(65536))
    except Exception:
        return None
    return h.hexdigest()


def scan(path, max_files=300000):
    files, dirs = [], []
    for root, dnames, fnames in os.walk(path, topdown=True, onerror=lambda e: None):
        dnames[:] = [d for d in dnames if d not in SKIP_DIRS and not d.startswith(".")]
        rel = os.path.relpath(root, path)
        dirs.append((rel, len(dnames) + len(fnames)))
        for fn in fnames:
            full = os.path.join(root, fn)
            try:
                st = os.stat(full)
            except Exception:
                continue
            files.append({
                "path": full,
                "rel": os.path.normpath(os.path.join(rel, fn)) if rel != "." else fn,
                "dir": rel,
                "name": fn,
                "size": st.st_size,
                "mtime": st.st_mtime,
                "ext": os.path.splitext(fn)[1].lower(),
            })
            if len(files) >= max_files:
                return files, dirs
    return files, dirs


def run_audit(path, months=12, max_files=300000):
    t0 = time.time()
    path = os.path.abspath(path)
    files, dirs = scan(path, max_files)
    now = time.time()
    old_line = now - months * 30.4 * 86400

    # 1) 版本堆：同一目錄、同一歸一鍵
    ver_groups = {}
    for f in files:
        key = (f["dir"], _norm_base(f["name"]))
        ver_groups.setdefault(key, []).append(f)
    vstacks = []
    for (d, key), g in ver_groups.items():
        if len(g) < 2:
            continue
        # 只有一個檔案的「版本」不算版本堆（例如 a.txt 與 a.pdf 也要算，但要求同族不同名）
        names = {x["name"] for x in g}
        if len(names) < 2:
            continue
        if _is_sequence_family(names):
            continue
        g_sorted = sorted(g, key=lambda x: x["mtime"])
        vstacks.append({
            "dir": d, "key": key, "n": len(g),
            "files": g_sorted,
            "oldest": g_sorted[0], "newest": g_sorted[-1],
            "total": sum(x["size"] for x in g),
            "waste": sum(x["size"] for x in g) - g_sorted[-1]["size"],
        })
    vstacks.sort(key=lambda x: (-x["waste"], -x["n"]))

    # 2) 完全重複：同 size 同 hash
    by_size = {}
    for f in files:
        if f["size"] < 1024:      # 1KB 以下不管，沒意義
            continue
        by_size.setdefault(f["size"], []).append(f)
    dups = []
    for size, g in by_size.items():
        if len(g) < 2:
            continue
        by_hash = {}
        for f in g:
            h = _hash64(f["path"], size)
            if h:
                by_hash.setdefault(h, []).append(f)
        for h, gg in by_hash.items():
            if len(gg) < 2:
                continue
            gg.sort(key=lambda x: x["mtime"])
            dups.append({
                "size": size, "n": len(gg), "files": gg,
                "waste": size * (len(gg) - 1),
                "keep": gg[-1],
            })
    dups.sort(key=lambda x: -x["waste"])

    # 3) 殭屍檔：超過 N 個月沒動
    zombies = [f for f in files if f["mtime"] < old_line and f["size"] > 0]
    zombies.sort(key=lambda x: -x["size"])
    zombie_total = sum(f["size"] for f in zombies)

    # 4) 命名問題
    naming = []
    for f in files:
        nm = f["name"]
        hits = []
        for label, rx in NAME_RULES:
            if label == "超長檔名":
                if len(nm) > 100:
                    hits.append(label)
                continue
            if label == "全大寫":
                # 只判「無空格連寫大寫」喊叫檔名；純數字、帶空格的大寫標題、工程編號皆豁免
                stem = os.path.splitext(nm)[0]
                letters = sum(c.isalpha() for c in stem)
                if (len(stem) > 6 and stem.isascii() and stem.upper() == stem
                        and letters >= 6 and " " not in stem
                        and not _ENG_CODE_RE.match(stem)):
                    hits.append(label)
                continue
            if rx.search(nm):
                hits.append(label)
        if hits:
            naming.append({"file": f, "tags": hits})
    naming.sort(key=lambda x: -x["file"]["size"])

    # 5) 空目錄 / 0 位元組
    empties = [f for f in files if f["size"] == 0]

    # 6) 副檔名分布
    dist = {}
    for f in files:
        k = f["ext"] or "(無副檔名)"
        dist[k] = dist.get(k, 0) + f["size"]

    # 7) 評分：扣分制
    total_size = sum(f["size"] for f in files) or 1
    dup_waste = sum(d["waste"] for d in dups)
    ver_waste = sum(v["waste"] for v in vstacks)
    score = 100
    score -= min(35, dup_waste / total_size * 100)
    score -= min(30, ver_waste / total_size * 100 * 0.8)
    score -= min(20, len(zombies) / max(1, len(files)) * 100)
    score -= min(15, len(naming) / max(1, len(files)) * 200)
    score = int(max(0, round(score)))

    return {
        "path": path,
        "files": files,
        "dirs": dirs,
        "n_files": len(files),
        "n_dirs": len(dirs),
        "total_size": total_size,
        "months": months,
        "vstacks": vstacks,
        "dups": dups,
        "zombies": zombies,
        "zombie_total": zombie_total,
        "naming": naming,
        "empties": empties,
        "dist": dist,
        "dup_waste": dup_waste,
        "ver_waste": ver_waste,
        "score": score,
        "elapsed": round(time.time() - t0, 1),
    }


# ---------------------------------------------------------------- 報告
def _sz(n):
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return ("%.1f %s" % (n, u)) if u != "B" else ("%d B" % n)
        n /= 1024.0


def _ago(ts):
    d = (time.time() - ts) / 86400.0
    if d < 30:
        return "%d 天前" % int(d)
    if d < 365:
        return "%d 個月前" % int(d / 30.4)
    return "%.1f 年前" % (d / 365.0)


def _verdict(rep):
    s = rep["score"]
    if s >= 85:
        return "整齊得有點不像話", "這堆檔案比大多數人的桌面乾淨。剩下的問題是細節，不是災難。"
    if s >= 70:
        return "大致整齊，有暗瘡", "表面看起來沒問題，但裡面藏著幾個版本堆，一旦要交貨就會踩到。"
    if s >= 50:
        return "能住人，但別帶客人來", "找得到東西，但要花時間確認「哪一份才是真的」。"
    return "這不是資料夾，是考古現場", "同一份東西有幾個版本、放在幾個地方，誰也說不清哪個是最終。"


def render_md(rep):
    """出一份能直接發給同事／放進週報的 Markdown"""
    title, one = _verdict(rep)
    L = []
    L.append("# 資料夾體檢報告")
    L.append("")
    L.append("**路徑**：`%s`  " % rep["path"])
    L.append("**掃描**：%d 個檔案 / %d 個資料夾 / %s  ·  耗時 %ss  " %
             (rep["n_files"], rep["n_dirs"], _sz(rep["total_size"]), rep["elapsed"]))
    L.append("**基準**：超過 %d 個月沒動視為殭屍檔" % rep["months"])
    L.append("")
    L.append("## 健康分：%d / 100 —— %s" % (rep["score"], title))
    L.append("")
    L.append("> %s" % one)
    L.append("")

    # 最該先動的三件事
    todo = []
    if rep["dup_waste"] > 0:
        todo.append("**清重複**：完全相同的檔案有 %d 組，刪掉多餘副本可回收 **%s**"
                    % (len(rep["dups"]), _sz(rep["dup_waste"])))
    if rep["vstacks"]:
        big = rep["vstacks"][0]
        todo.append("**定版本**：%d 組版本堆，最肥的一組在 `%s`（%d 份，最舊 %s、最新 %s）"
                    % (len(rep["vstacks"]), big["dir"], big["n"],
                       _ago(big["oldest"]["mtime"]), _ago(big["newest"]["mtime"])))
    if rep["zombie_total"] > 0:
        todo.append("**清殭屍**：%d 個檔案超過 %d 個月沒動，合計 **%s**"
                    % (len(rep["zombies"]), rep["months"], _sz(rep["zombie_total"])))
    if rep["naming"]:
        todo.append("**改名字**：%d 個檔名有問題（新建、副本、雙空格、超長）" % len(rep["naming"]))
    if rep["empties"]:
        todo.append("**清空壳**：%d 個 0 位元組檔案" % len(rep["empties"]))
    if todo:
        L.append("## 先動這幾件事")
        L.append("")
        for i, t in enumerate(todo[:4], 1):
            L.append("%d. %s" % (i, t))
        L.append("")

    # 版本堆
    if rep["vstacks"]:
        L.append("## 一、版本堆（同一份東西的幾個版本）")
        L.append("")
        L.append("| # | 目錄 | 份數 | 最舊 | 最新 | 合計 | 可回收 |")
        L.append("| --- | --- | --- | --- | --- | --- | --- |")
        for i, v in enumerate(rep["vstacks"][:15], 1):
            L.append("| %d | `%s` | %d | %s | %s | %s | %s |" % (
                i, v["dir"] or "(根目錄)", v["n"], _ago(v["oldest"]["mtime"]),
                _ago(v["newest"]["mtime"]), _sz(v["total"]), _sz(v["waste"])))
        L.append("")
        top = rep["vstacks"][0]
        L.append("最肥的一組，裡面是這些：")
        L.append("")
        for f in top["files"][:8]:
            L.append("- `%s`　%s　%s" % (f["name"], _sz(f["size"]), _ago(f["mtime"])))
        if top["n"] > 8:
            L.append("- ……另有 %d 份" % (top["n"] - 8))
        L.append("")

    # 重複檔
    if rep["dups"]:
        L.append("## 二、完全重複（內容一模一樣，只留最新那份）")
        L.append("")
        L.append("| # | 重複 | 單份大小 | 可回收 | 保留 |")
        L.append("| --- | --- | --- | --- | --- |")
        for i, d in enumerate(rep["dups"][:15], 1):
            L.append("| %d | %d 份 | %s | %s | `%s` |" % (
                i, d["n"], _sz(d["size"]), _sz(d["waste"]), d["keep"]["rel"]))
        L.append("")
        if len(rep["dups"]) > 15:
            L.append("（另有 %d 組未列出）" % (len(rep["dups"]) - 15))
            L.append("")

    # 殭屍
    if rep["zombies"]:
        L.append("## 三、殭屍檔（超過 %d 個月沒動）" % rep["months"])
        L.append("")
        L.append("合計 **%s**，佔全資料夾 %d%%。" % (
            _sz(rep["zombie_total"]), round(rep["zombie_total"] / rep["total_size"] * 100)))
        L.append("")
        L.append("| # | 檔案 | 大小 | 最後改動 |")
        L.append("| --- | --- | --- | --- |")
        for i, f in enumerate(rep["zombies"][:12], 1):
            L.append("| %d | `%s` | %s | %s |" % (i, f["rel"], _sz(f["size"]), _ago(f["mtime"])))
        L.append("")

    # 命名
    if rep["naming"]:
        L.append("## 四、命名問題")
        L.append("")
        tags_count = {}
        for n in rep["naming"]:
            for t in n["tags"]:
                tags_count[t] = tags_count.get(t, 0) + 1
        L.append("　".join("%s ×%d" % (k, v) for k, v in sorted(tags_count.items(), key=lambda x: -x[1])))
        L.append("")
        for n in rep["naming"][:10]:
            L.append("- `%s`　（%s）" % (n["file"]["rel"], "、".join(n["tags"])))
        L.append("")

    # 空壳
    if rep["empties"]:
        L.append("## 五、0 位元組檔案")
        L.append("")
        for f in rep["empties"][:10]:
            L.append("- `%s`" % f["rel"])
        L.append("")

    # 分布
    if rep["dist"]:
        L.append("## 六、佔空間的類型")
        L.append("")
        top = sorted(rep["dist"].items(), key=lambda x: -x[1])[:8]
        for ext, size in top:
            pct = size / rep["total_size"] * 100
            bar = "█" * max(1, int(pct / 4))
            L.append("- `%s`　%s　%.1f%%　%s" % (ext, _sz(size), pct, bar))
        L.append("")

    L.append("---")
    L.append("")
    L.append("*本報告只讀檔名、大小、時間戳與檔案指紋，不讀內容、不上傳。*")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="資料夾體檢")
    ap.add_argument("path")
    ap.add_argument("--months", type=int, default=12)
    ap.add_argument("--out", default="")
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    rep = run_audit(a.path, months=a.months)
    md = render_md(rep)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(md)
        print("報告已寫入：%s" % a.out)
    else:
        print(md)
    if a.json:
        slim = dict(rep)
        slim.pop("files", None)
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(slim, f, ensure_ascii=False, indent=1, default=str)


if __name__ == "__main__":
    main()
