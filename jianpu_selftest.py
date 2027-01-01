#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
jianpu_selftest.py — jianpu_midi.py 轻量自检脚本（45 项检查，无需 pretty_midi，不写盘）

用法：
    python jianpu_selftest.py

退出码：0 = 全部通过；1 = 有用例失败
"""
import os
import sys

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import jianpu_midi as J          # noqa: E402

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  [PASS] " if cond else "  [FAIL] ") + name + (("   <- " + str(detail)) if (detail and not cond) else ""))


def pitches(res, tonic=None):
    return [p for b in res["bars"] for p, _ in b["events"] if p is not None]


def totals(res):
    return [b["total"] for b in res["bars"]]


print("=" * 66)
print("jianpu_midi.py 自检套件")
print("=" * 66)

# ---------------------------------------------------------------- 1 归一化
print("\n[1] 记号归一化")
n = J.normalize_text("6̣ 1̇ 2̲ ，（1）｜")
check("U+0323 组合下点 → ,", "6," in n, n)
check("U+0307 组合上点 → '", "1'" in n, n)
check("U+0332 组合下划线 → ,", "2," in n, n)
check("全角逗号/括号/竖线 → 半角", "," in n and "(" in n and "|" in n, n)

# ---------------------------------------------------------------- 2 D1 解析
print("\n[2] D1 方言解析")
r = J.parse_bars("1 = C  4/4  ♩ = 90\n| 3  5_6  5  3 |")
check("四分 + 八分对：4 拍", abs(r["bars"][0]["total"] - 4) < 1e-9, totals(r))
check("音数 5", len(pitches(r)) == 5, len(pitches(r)))
r = J.parse_bars("1 = C 4/4\n| 1  -  1  - |")
check("延音线 - 延长一拍：4 拍", abs(r["bars"][0]["total"] - 4) < 1e-9, totals(r))
r = J.parse_bars("1 = C 4/4\n| 0 0 0 0 |")
check("休止符 0：4 拍且 0 音", abs(r["bars"][0]["total"] - 4) < 1e-9 and len(pitches(r)) == 0,
      (totals(r), len(pitches(r))))
r = J.parse_bars("1 = C 4/4\n| 7_7_6  7  - |")
check("三连音 7_7_6 = 1 拍", abs(r["bars"][0]["total"] - 3.0) < 1e-9, totals(r))
check("三连音音数 4", len(pitches(r)) == 4, len(pitches(r)))

# ---------------------------------------------------------------- 3 D2 方言
print("\n[3] D2 方言（音高(拍数)）")
r = J.parse_bars("1 = F4 4/4 ♩=76\nb05  Dm9   | 6,(1.5) 2(.5) 3(1) 5(1) | Σ=4拍")
check("D2 行解析出 1 小节", len(r["bars"]) == 1, len(r["bars"]))
check("D2 拍数 = 4", abs(r["bars"][0]["total"] - 4) < 1e-9, totals(r))
check("D2 无记号错误", len(r["errors"]) == 0, r["errors"])
check("D2 音高 4 枚", len(pitches(r)) == 4, len(pitches(r)))
check("D2 调号 = F4(65)", r["state"]["tonic"] == 65, r["state"]["tonic"])
check("D2 速度 = 76", r["state"]["bpm"] == 76, r["state"]["bpm"])
r = J.parse_bars("1 = F4 4/4\nb01  Dm9 | 0(4) | Σ=4拍")
check("D2 休止 0(4)", abs(r["bars"][0]["total"] - 4) < 1e-9 and len(pitches(r)) == 0,
      (totals(r), len(pitches(r))))

# ---------------------------------------------------------------- 4 度量校验
print("\n[4] 小节拍数校验")
r = J.parse_bars("1 = C 4/4\n| 1 2 3 4 | 2· 3 2 1 | 1 2 3 4 |")
check("错拍被抓住（4.5 拍）", len(r["barerrs"]) == 1, r["barerrs"])
check("错拍小节号正确", r["barerrs"] and r["barerrs"][0]["bar"] == 2, r["barerrs"])
r = J.parse_bars("1 = C 4/4\n| 1 2 3 4 | 1 2 3 4 |")
check("全对时无错拍", len(r["barerrs"]) == 0, r["barerrs"])
r = J.parse_bars("1 = C 4/4\n| 1 2 3 | 1 2 3 4 |")
check("首尾不足一拍不报错（弱起豁免）", len(r["barerrs"]) == 0, r["barerrs"])

# ---------------------------------------------------------------- 5 记号错误
print("\n[5] 非法记号")
r = J.parse_bars("1 = C 4/4\n| 7__6  7  - |")
check("空下划线被抓出", len(r["errors"]) == 1, r["errors"])
check("报错信息给出可执行改法", "7_7_6" in r["errors"][0]["msg"], r["errors"])
r = J.parse_bars("1 = C 4/4\n| 7__6  7  - |", allow_legacy_triplet=True)
check("--allow-legacy-triplet 后无错", len(r["errors"]) == 0, r["errors"])

# ---------------------------------------------------------------- 6 头部解析
print("\n[6] 头部解析")
r = J.parse_bars("# 《某曲》\n# 1 = G   4/4   ♩ = 142   · 40 小节\n| 1 2 3 4 |")
check("注释里的头部能读出", r["state"]["tonic"] == 67 and r["state"]["bpm"] == 142,
      (r["state"]["tonic"], r["state"]["bpm"]))
r = J.parse_bars("1 = C 4/4 ♩ = 84\n| 1 2 3 4 |")
check("正常头部", r["state"]["tonic"] == 60 and r["state"]["bpm"] == 84, r["state"])
r = J.parse_bars("1 = D 4/4 ♩ = 124 mode=minor\n| 1 2 3 4 |")
check("mode=minor 标记生效", r["state"]["mode"] == "minor", r["state"])
r = J.parse_bars("# 1 = G 4/4 ♩=142 · 小调（6 为主音 = E 小调）\n| 1 2 3 4 |")
check("散文里的「小调」不会误触发切换", r["state"]["mode"] == "major", r["state"])

# ---------------------------------------------------------------- 7 散文行
print("\n[7] 散文 / 说明行不误判")
r = J.parse_bars("1 = C 4/4\n| C | Am | F | G |\n| 1 2 3 4 |")
check("和弦走向行被跳过（不产生幽灵小节）", len(r["bars"]) == 1, len(r["bars"]))
check("和弦走向行不报错", len(r["errors"]) == 0, r["errors"])

# ---------------------------------------------------------------- 8 小调模式
print("\n[8] 小调模式")
major = J.DEGREE_MAJOR
minor = J.DEGREE_MINOR
check("大调表与旧版逐字一致（回归锁）",
      {0: "1", 2: "2", 4: "3", 5: "4", 7: "5", 9: "6", 11: "7",
       1: "#1", 3: "#2", 6: "#4", 8: "#5", 10: "#6"} == major, major)
check("小调 Dm：F→3（♭3）", minor[3] == "3", minor)
check("小调 Dm：B♭→6（b6）", minor[8] == "6", minor)
check("小调 Dm：C→7（b7）", minor[10] == "7", minor)
check("小调 Dm：G#→#4", minor[6] == "#4", minor)
p = 62 + 3
check("小调 F 的音高 = 65（=Dm 的 ♭3）", J._pitch_of("", 3, "", {"tonic": 62}, J.SCALE_MINOR) == 65)
check("大调 F 的音高 = 65（=C 的 4）", J._pitch_of("", 4, "", {"tonic": 60}, J.SCALE_MAJOR) == 65)

# ---------------------------------------------------------------- 9 渲染
print("\n[9] 渲染（→ 简谱）")
st = {"tonic": 60, "beats_per_bar": 4, "bpm": 90, "mode": "major"}
notes = [(0, 1.0, 60), (1, 0.5, 62), (1.5, 0.5, 64), (2, 1.5, 65),
         (3.5, 0.5, 67), (4, 2.0, 69), (6, 0.25, 71), (6.25, 0.25, 72),
         (6.5, 1.5, 72), (8, 4.0, 60)]
for fmt in ("d1", "d2"):
    lines = J.render_jianpu(notes, st, fmt=fmt)
    bad = [i + 1 for i, ln in enumerate(lines)
           if (lambda rr: rr["bars"] and abs(rr["bars"][0]["total"] - 4) > 1e-9)(J.parse_bars(ln + "\n"))]
    rr = J.parse_bars("\n".join(lines))
    got = pitches(rr)
    check("[%s] 渲染每行严格 4 拍" % fmt, not bad, bad)
    check("[%s] 渲染→回读 音高一致" % fmt, got == [n[2] for n in notes], (got, [n[2] for n in notes]))
lines = J.render_jianpu([(0, 6.0, 60), (6, 2.0, 62)], st, fmt="d1")
rr = [J.parse_bars(l + "\n")["bars"][0]["total"] for l in lines]
check("跨小节长音被裁切（每行 4 拍）", all(abs(t - 4) < 1e-9 for t in rr), rr)

# ---------------------------------------------------------------- 10 旧版兼容
print("\n[10] 向后兼容")
check("jianpu_to_events 旧签名仍在", hasattr(J, "jianpu_to_events"))
ev, state = J.jianpu_to_events("1 = C 4/4 ♩ = 84\n| 3  5_6  5  3 |")
check("旧签名返回 (events, state)", isinstance(ev, list) and isinstance(state, dict))
check("旧签名事件格式 = [(pitch|None, beats)]",
      len(ev) == 5 and isinstance(ev[0], tuple) and len(ev[0]) == 2, ev[:2])

# ---------------------------------------------------------------- 汇总
print("\n" + "=" * 66)
print("通过 %d / %d" % (len(PASS), len(PASS) + len(FAIL)))
if FAIL:
    print("失败用例：")
    for f in FAIL:
        print("   [FAIL] " + f)
print("=" * 66)

sys.exit(1 if FAIL else 0)
