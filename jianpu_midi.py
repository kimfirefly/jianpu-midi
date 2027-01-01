#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
jianpu_midi.py — 简谱（数字记谱）与 MIDI 双向转换工具

纯文本解析（normalize_text / parse_bars / jianpu_to_events / render_jianpu 等）
不依赖 pretty_midi；只有读写 .mid 的子命令会在函数内部导入 pretty_midi。

文本格式约定
------------
头部行：  1 = C   4/4   ♩ = 84          （调号 / 拍号 / 速度均可省略，默认 C、4/4、90 BPM）
          1 = D   4/4   bpm = 120 mode=minor
          调号支持 # / b 与可选八度数字（如 1 = F#4、1 = Bb，默认八度为 4）。
          调式只认显式 mode=major / mode=minor 或命令行 --mode；散文里的“小调”不触发切换。
          以 # / 【 / [ 开头的行视为注释，但严格形如 "# 1 = G ..." 的注释头仍会解析。
音符：    1-7（do-si），0 = 休止符；升降前缀 # / b
八度：    后缀 , = 低八度，后缀 ' = 高八度（可叠写，如 1,,、5''）；
          组合下点 U+0323、组合上点 U+0307、组合下划线 U+0332 会归一化为 , 或 '
节奏：    小节写在竖线 | 内。空格分隔的记号占一拍，细分规则如下：
          "5_6"    = 一拍内均分（2 枚各 0.5 拍；3 枚如 "7_7_6" 为三连音各 1/3 拍，N 枚各 1/N 拍）
          "/"      = 在所在格时值基础上减半（"5/" = 0.5 拍，"5//" = 0.25 拍）
          "·"      = 附点，所在格时值 × 1.5（中点 U+00B7，如 "5·" = 1.5 拍、"5·/" = 0.75 拍）
          "-"      = 独立记号，延长同小节前一个事件 1 拍（休止符后同样有效）
D2 方言： "6,(1.5) 2(.5) 3(1) 5(1)" = 音高后紧跟 (拍数)，显式指定时值（拍）；
          支持行首 "b05" 小节标签与行尾 "Σ=4拍" 汇总标注（解析前剥离）
其他行：  整行未产生任何音符/休止事件时视为说明文字整行跳过，不报错也不计入小节

子命令
------
  python jianpu_midi.py to-midi   曲谱.txt 输出.mid [--velocity 80] [--mode major|minor]
  python jianpu_midi.py to-jianpu 输入.mid [输出.txt] [--track 0] [--key C] [--mode ...] [--format d1|d2]
  python jianpu_midi.py to-seed   曲谱.txt 输出.mid [--bars N]
  python jianpu_midi.py check     曲谱.txt [--mode ...]
"""
import argparse
import math
import re
import sys
from pathlib import Path

# ---------------------------------------------------------------- 常量表
# 自然大调 / 自然小调 的音级→半音
SCALE_MAJOR = {1: 0, 2: 2, 3: 4, 4: 5, 5: 7, 6: 9, 7: 11}
SCALE_MINOR = {1: 0, 2: 2, 3: 3, 4: 5, 5: 7, 6: 8, 7: 10}

# 半音→音名。
# 大调音级→简谱记号表（平行大调记法）
DEGREE_MAJOR = {0: "1", 2: "2", 4: "3", 5: "4", 7: "5", 9: "6", 11: "7",
                1: "#1", 3: "#2", 6: "#4", 8: "#5", 10: "#6"}
DEGREE_MINOR = {0: "1", 1: "#1", 2: "2", 3: "3", 4: "#3", 5: "4",
                6: "#4", 7: "5", 8: "6", 9: "#6", 10: "7", 11: "#7"}

TONIC = {"C": 60, "D": 62, "E": 64, "F": 65, "G": 67, "A": 69, "B": 71}

DOT_BELOW = "\u0323"     # 组合下点
DOT_ABOVE = "\u0307"     # 组合上点
LOW_LINE = "\u0332"      # 组合下划线（低八度记号）

TOKEN_RE = re.compile(r"^([#b]?)([0-7])([',]*)(·?)(/*)$")               # D1
D2_RE = re.compile(r"^([#b]?)([0-7])([',]*)\(([\d.]+)\)$")             # D2
HEADER_RE = re.compile(r"1\s*=\s*([A-G])([#b]?)(\d*)")
HEADER_LINE_RE = re.compile(r"^\s*#?\s*1\s*=\s*[A-G]")   # 严格头部行（含被注释掉的头部）

# D1 可直接书写的时值（拍）→ 记号构造
D1_DUR = [
    (4.00, "x", 3), (3.00, "x", 2), (2.00, "x", 1),
    (1.50, "x·", 0), (1.00, "x", 0),
    (0.75, "x·/", 0), (0.50, "x/", 0), (0.25, "x//", 0),
]


class JianpuError(Exception):
    """简谱文本的结构性错误（非法记号 / 小节拍数不符）"""


# ---------------------------------------------------------------- 归一化
def normalize_text(text):
    """全角→半角；组合八度符号→ASCII。保证不同编辑器下解析一致。"""
    t = text
    for a, b in (("，", ","), ("（", "("), ("）", ")"), ("｜", "|"),
                 ("　", " "), ("＝", "="), ("’", "'"), ("‘", "'"),
                 ("“", "'"), ("”", "'"), ("–", "-"), ("—", "-")):
        t = t.replace(a, b)
    # 组合八度记号 → ASCII（U+0332 组合下划线一并归入低八度）
    t = t.replace(DOT_BELOW, ",").replace(DOT_ABOVE, "'").replace(LOW_LINE, ",")
    return t


def parse_header(line, state):
    m = HEADER_RE.search(line)
    if m:
        letter, acc, oct_ = m.group(1), m.group(2), m.group(3)
        pc = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[letter]
        pc += 1 if acc == "#" else (-1 if acc == "b" else 0)
        oct_i = int(oct_) if oct_ else 4
        state["tonic"] = 60 + pc + (oct_i - 4) * 12
    m = re.search(r"(\d+)\s*/\s*(\d+)", line)
    if m:
        num, den = int(m.group(1)), int(m.group(2))
        state["beats_per_bar"] = num * (4 // den) if den else 4
    # 速度：兼容 [♩qQ] = N、四分音符 = N、bpm = N
    m = re.search(r"[♩qQ]\s*=\s*(\d+)", line)
    if not m:
        m = re.search(r"四分音符\s*=\s*(\d+)", line)
    if not m:
        m = re.search(r"\bbpm\s*=\s*(\d+)", line, re.I)
    if m:
        state["bpm"] = int(m.group(1))
    # 调式：只认显式标记 mode=minor / mode=major（或命令行 --mode）；
    # 注释或说明文字里的“小调”字样不自动切换，以免改变平行大调框架下的既有音高。
    m = re.search(r"\bmode\s*=\s*(major|minor)\b", line, re.I)
    if m:
        state["mode"] = m.group(1).lower()


def _pitch_of(acc, deg, octs, state, scale):
    semis = scale[deg] + (1 if acc == "#" else (-1 if acc == "b" else 0))
    shift = 12 * (octs.count("'") - octs.count(","))
    return state["tonic"] + semis + shift


# ---------------------------------------------------------------- 解析
def parse_bars(text, mode="major", allow_legacy_triplet=False):
    """
    解析简谱文本 → 结构化小节列表。

    返回 dict:
      state   : {tonic, beats_per_bar, bpm, mode}
      bars    : [{no, label, tokens, events:[(pitch|None, beats)], total, raw}]
      errors  : [{bar, token, msg}]        记号级硬错误
      barerrs : [{bar, label, total, expect, raw}]  小节拍数不符
      events  : [(pitch|None, beats)]      全部小节的扁平事件流
    """
    state = {"tonic": 60, "beats_per_bar": 4, "bpm": 90, "mode": mode}
    scale = SCALE_MINOR if mode == "minor" else SCALE_MAJOR
    bars, errors = [], []

    for ln_no, raw in enumerate(normalize_text(text).splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith(("#", "【", "[")):
            # 注释行里若严格形如 "# 1 = X" 仍按头部解析，其余注释行跳过
            if HEADER_LINE_RE.match(line):
                parse_header(line, state)
                scale = SCALE_MINOR if state["mode"] == "minor" else SCALE_MAJOR
            continue
        # D2 行内标签（bNN 与和弦说明）与 Σ=N拍 标注先剥离，
        # 避免其中的 "=" 让整行被误判成头部行
        label = None
        m = re.match(r"\s*b(\d{1,3})\b\s*\S*", line)
        if m:
            label = int(m.group(1))
        line = re.sub(r"Σ\s*=\s*[\d.]+\s*拍", " ", line)
        line = re.sub(r"^\s*b\d{1,3}\b\s*\S*", " ", line)
        if not line.strip():
            continue
        if "=" in line and not line.startswith("|"):
            parse_header(line, state)
            scale = SCALE_MINOR if state["mode"] == "minor" else SCALE_MAJOR
            continue

        parts = line.split("|")
        chunks = parts[1:-1] if len(parts) >= 3 else parts[1:]
        line_bar0, line_err0, line_ev = len(bars), len(errors), 0
        for chunk in chunks:
            tokens = chunk.split()
            if not tokens:
                continue
            events, orphan, notes = [], 0, []
            for tok in tokens:
                if tok == "-":
                    if events:
                        p, d = events[-1]
                        events[-1] = (p, d + 1.0)
                    else:
                        orphan += 1
                    continue
                # D2：显式拍数
                m2 = D2_RE.match(tok)
                if m2:
                    acc, deg, octs, dur = m2.group(1), int(m2.group(2)), m2.group(3), float(m2.group(4))
                    if deg == 0:
                        events.append((None, dur))                 # 休止符
                    else:
                        events.append((_pitch_of(acc, deg, octs, state, scale), dur))
                    notes.append(tok)
                    continue
                # D1：一拍内细分
                subs = tok.split("_")
                if any(p == "" for p in subs):
                    if not allow_legacy_triplet:
                        errors.append({
                            "bar": len(bars) + 1, "line": ln_no, "token": tok,
                            "msg": ("非法记号：空下划线（__）。"
                                    "三连音请写成 7_7_6（_ 连接 3 枚音，slot=1/3）；"
                                    "两枚八分请写成 7_6。"
                                    "确需按三连音解读可加 --allow-legacy-triplet")})
                        continue
                    fixed = []
                    for p in subs:
                        fixed.append(fixed[-1] if (p == "" and fixed) else p)
                    subs = fixed
                slot = 1.0 / len(subs)
                ok = True
                for p in subs:
                    m = TOKEN_RE.match(p)
                    if not m:
                        errors.append({"bar": len(bars) + 1, "line": ln_no, "token": tok,
                                       "msg": "无法解析的记号 '%s'" % p})
                        ok = False
                        break
                    acc, deg, octs, dot, slash = m.groups()
                    dur = slot * (1.5 if dot else 1.0) * (0.5 ** len(slash))
                    if int(deg) == 0:
                        events.append((None, dur))          # 休止符
                    else:
                        events.append((_pitch_of(acc, int(deg), octs, state, scale), dur))
                if ok:
                    notes.append(tok)
            total = sum(d for _, d in events) + orphan
            line_ev += len(events) + orphan
            bars.append({"no": len(bars) + 1, "label": label, "tokens": tokens,
                         "events": events, "total": total, "orphan": orphan,
                         "raw": " ".join(tokens)})
        # 整行没有产出任何有效事件 → 判为散文行（说明 / 和弦走向 / 配器等），整行回滚且不报错
        if line_ev == 0:
            del bars[line_bar0:]
            del errors[line_err0:]

    # 小节拍数校验：首尾允许不足（弱起/收束），其余必须严格相等
    bpb = state["beats_per_bar"]
    barerrs = []
    n = len(bars)
    for i, b in enumerate(bars):
        if i == 0 or i == n - 1:
            continue
        if abs(b["total"] - bpb) > 1e-6:
            barerrs.append({"bar": b["no"], "label": b["label"], "total": round(b["total"], 4),
                            "expect": bpb, "raw": b["raw"]})
    flat = []
    for b in bars:
        flat.extend(b["events"])
    return {"state": state, "bars": bars, "errors": errors, "barerrs": barerrs, "events": flat}


def jianpu_to_events(text, mode="major", allow_legacy_triplet=False):
    """返回 (events, state)。events = [(pitch|None, beats)]"""
    r = parse_bars(text, mode=mode, allow_legacy_triplet=allow_legacy_triplet)
    return r["events"], r["state"]


# ---------------------------------------------------------------- 渲染（→ 简谱）
def degree_of(pitch, tonic, mode="major"):
    """绝对音高 → 简谱音名。大调用平行大调记法，小调用中文小调惯例。"""
    table = DEGREE_MINOR if mode == "minor" else DEGREE_MAJOR
    rel = pitch - tonic
    oct_shift = rel // 12
    tok = table[rel % 12]
    if oct_shift > 0:
        tok += "'" * oct_shift
    elif oct_shift < 0:
        tok += "," * (-oct_shift)
    return tok


def _fmt_num(x):
    s = ("%.4f" % x).rstrip("0").rstrip(".")
    return s if s else "0"


def _encode_note(tok, dur, fmt):
    """把一个音符（时长 dur 拍）编码成简谱记号序列。"""
    if fmt == "d2":
        return ["%s(%s)" % (tok, _fmt_num(dur))]
    out, rem = [], round(dur, 4)
    while rem > 1e-6:
        for val, pat, extra in D1_DUR:
            if rem >= val - 1e-6:
                out.append(pat.replace("x", tok))
                out.extend(["-"] * extra)
                rem = round(rem - val, 4)
                break
        else:
            break   # 余数 < 0.25：交给上层补足（理论上不会出现，dur 已对齐网格）
    return out


def _encode_rest(t, end, fmt="d1"):
    """休止：按拍内相位选步长（整拍 1.0、半拍 0.5、其余 0.25）。"""
    out = []
    while end - t > 1e-6:
        frac = t % 1.0
        if abs(frac) < 1e-6:
            step = 1.0
        elif abs(frac - 0.5) < 1e-6:
            step = 0.5
        else:
            step = 0.25
        step = min(step, end - t)
        step = round(step, 4)
        if step < 0.25:
            step = 0.25
        if fmt == "d2":
            out.append("0(%s)" % _fmt_num(step))
        else:
            out.append({1.0: "0", 0.5: "0/", 0.25: "0//"}.get(step, "0//"))
        t = round(t + step, 4)
    return out


def render_jianpu(notes, state, fmt="d1", bpb=None, grid=0.5):
    """
    notes: [(start_beat, dur_beat, pitch)]  →  逐小节简谱文本行。
    跨小节的音符会被裁切并在下一小节续接，因此【每一行严格等于一小节】。
    """
    bpb = bpb or state["beats_per_bar"]
    segs = []
    for s, d, p in notes:
        t = s
        while t < s + d - 1e-9:
            bar_end = (math.floor(t / bpb + 1e-9) + 1) * bpb
            e = min(t + (s + d - t), bar_end)
            segs.append((round(t, 4), round(e - t, 4), p))
            t = e
    segs.sort(key=lambda x: (x[0], -x[1]))
    lines, i, n = [], 0, len(segs)
    if not segs:
        return lines
    total = max(s + d for s, d, _ in segs)
    nbar = max(1, int(math.ceil(total / bpb - 1e-9)))
    for b in range(nbar):
        b0 = b * bpb
        b1 = b0 + bpb
        toks, t = [], b0
        while i < n and segs[i][0] < b1 - 1e-9:
            s, d, p = segs[i]
            if s < t - 1e-9:
                i += 1          # 同起点/重叠音：只保留先出现的一个
                continue
            if s > t + 1e-9:
                toks += _encode_rest(t, s, fmt)
                t = s
            tok = degree_of(p, state["tonic"], state.get("mode", "major"))
            onset = s - b0
            # 同拍内两个八分 → 合并成 a_b
            if (fmt == "d1" and abs(d - 0.5) < 1e-6 and i + 1 < n
                    and abs(segs[i + 1][0] - (s + 0.5)) < 1e-6
                    and abs(segs[i + 1][1] - 0.5) < 1e-6
                    and abs(onset - round(onset)) < 1e-6):
                tok2 = degree_of(segs[i + 1][2], state["tonic"], state.get("mode", "major"))
                toks.append(tok + "_" + tok2)
                t = s + 1.0
                i += 2
                continue
            toks += _encode_note(tok, d, fmt)
            t = s + d
            i += 1
        if t < b1 - 1e-9:
            toks += _encode_rest(t, b1, fmt)
        lines.append("| " + "  ".join(toks) + " |")
    return lines


# ---------------------------------------------------------------- CLI
def _load_pm(path):
    import pretty_midi
    return pretty_midi.PrettyMIDI(path)


def cmd_to_midi(args):
    text = Path(args.input).read_text(encoding="utf-8")
    r = parse_bars(text, mode=args.mode, allow_legacy_triplet=args.allow_legacy_triplet)
    state = r["state"]
    if r["errors"]:
        print("[错误] 记号错误：", file=sys.stderr)
        for e in r["errors"][:20]:
            print("   第 %d 小节（行 %d）%s：%s" % (e["bar"], e["line"], e["token"], e["msg"]),
                  file=sys.stderr)
        if not args.lenient:
            sys.exit("转换中止。修好后重跑，或加 --lenient 强行转（会失真）。")
    if r["barerrs"]:
        print("[警告] 小节拍数不符 %d 处（每小节应为 %d 拍）：" % (len(r["barerrs"]), state["beats_per_bar"]),
              file=sys.stderr)
        for e in r["barerrs"][:20]:
            print("   第 %d 小节：%.2f 拍  | %s |" % (e["bar"], e["total"], e["raw"]), file=sys.stderr)
        if len(r["barerrs"]) > 20:
            print("   … 其余 %d 处省略" % (len(r["barerrs"]) - 20), file=sys.stderr)
        if args.strict:
            sys.exit("转换中止（--strict）。修好后重跑，或加 --lenient 强行转。")
        print("   → 未中止，但小节边界已失真，后续音会整体错位。", file=sys.stderr)

    import pretty_midi
    pm = pretty_midi.PrettyMIDI(initial_tempo=state["bpm"])
    inst = pretty_midi.Instrument(program=0, name="JianpuMelody")
    beat = 60.0 / state["bpm"]
    t, n_notes = 0.0, 0
    for pitch, beats in r["events"]:
        if pitch is not None:
            inst.notes.append(pretty_midi.Note(
                velocity=args.velocity, pitch=pitch,
                start=t, end=t + beats * beat * 0.95))
            n_notes += 1
        t += beats * beat
    pm.instruments.append(inst)
    pm.write(args.output)
    print(f"OK: {args.output} | {n_notes} 个音符 | 调号 1={state['tonic']} "
          f"| {state['bpm']} BPM | 总长 {round(t, 2)}s")


def cmd_to_jianpu(args):
    pm = _load_pm(args.input)
    insts = [i for i in pm.instruments if not i.is_drum and i.notes]
    if not insts:
        sys.exit("没有找到音符轨")
    inst = insts[args.track] if args.track < len(insts) else insts[0]
    tonic = TONIC[args.key[0].upper()]
    times, tempi = pm.get_tempo_changes()
    if len(tempi) > 0:
        bpm = float(tempi[0])          # 优先用文件里写入的速度
    else:
        bpm = pm.estimate_tempo() or 90
        while bpm > 160:               # 估速常见八度误判
            bpm /= 2
    beat = 60.0 / bpm
    notes = sorted(inst.notes, key=lambda n: n.start)

    # 网格自动检测：任一音符端点落在十六分位置（0.25 拍奇数倍）→ 细网格
    fine = False
    for n in notes:
        for x in (n.start, n.end):
            u = x / beat / 0.25
            if abs(u - round(u)) < 0.05 and round(u) % 2 == 1:
                fine = True
    grid = 0.25 if fine else 0.5

    # 拍号
    bpb = 4
    try:
        ts = pm.time_signature_changes
        if len(ts) and ts[0].numerator:
            bpb = int(ts[0].numerator) * (4 // int(ts[0].denominator))
    except Exception:
        pass

    cells = []
    for n in notes:
        sb = round(n.start / beat / grid) * grid
        eb = round(n.end / beat / grid) * grid
        db = max(grid, eb - sb)   # 端点对齐：忽略断奏缝隙
        cells.append((round(sb, 4), round(db, 4), n.pitch))

    state = {"tonic": tonic, "beats_per_bar": bpb, "bpm": int(round(bpm)), "mode": args.mode}
    # 小调模式在头部追加显式 mode=minor 标记，便于回读时恢复调式
    lines = ["1 = %s   %d/%d   ♩ = %d%s" % (args.key.upper(), bpb, 4, int(round(bpm)),
                                           "   mode=minor" if args.mode == "minor" else "")]
    lines += render_jianpu(cells, state, fmt=args.format, bpb=bpb, grid=grid)
    out_text = "\n".join(lines) + "\n"
    if args.output:
        Path(args.output).write_text(out_text, encoding="utf-8", newline="\n")
        print(f"OK: {args.output}")
    else:
        print(out_text)


def cmd_to_seed(args):
    """简谱 → 短 .mid 种子旋律片段（默认截取前 2 小节）。"""
    text = Path(args.input).read_text(encoding="utf-8")
    r = parse_bars(text, mode=args.mode, allow_legacy_triplet=args.allow_legacy_triplet)
    events, state = r["events"], r["state"]
    if not events:
        sys.exit("to-seed: 解析失败，没找到任何音符。")
    if r["errors"] and not args.lenient:
        for e in r["errors"][:10]:
            print("   第 %d 小节 %s：%s" % (e["bar"], e["token"], e["msg"]), file=sys.stderr)
        sys.exit("to-seed 中止（记号错误）。")

    beats_per_bar = state["beats_per_bar"]
    target_beats = beats_per_bar * args.bars
    kept, used = [], 0.0
    for ev in events:
        kept.append(ev)
        used += ev[1]
        if used >= target_beats:
            break

    import pretty_midi
    pm = pretty_midi.PrettyMIDI(initial_tempo=state["bpm"])
    inst = pretty_midi.Instrument(program=0, name="SeedMelody")
    beat = 60.0 / state["bpm"]
    t, n_notes = 0.0, 0
    for pitch, beats in kept:
        if pitch is not None:
            inst.notes.append(pretty_midi.Note(
                velocity=args.velocity, pitch=pitch,
                start=t, end=t + beats * beat * 0.95))
            n_notes += 1
        t += beats * beat
    pm.instruments.append(inst)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    pm.write(args.output)
    print(f"[to-seed] 保留前 {args.bars} 小节（{n_notes} 音）→ {args.output}")
    print(f"[to-seed] 调={state['tonic']} 拍={beats_per_bar} 速={state['bpm']} BPM")
    print("[to-seed] 已生成简短旋律 MIDI，可用于旋律模型种子或后续编辑。")


def cmd_check(args):
    """谱面体检：度量、记号、调式、终止。退出码 0=合格 1=有错拍 2=有记号错误。"""
    text = Path(args.input).read_text(encoding="utf-8")
    r = parse_bars(text, mode=args.mode, allow_legacy_triplet=args.allow_legacy_triplet)
    state, bars = r["state"], r["bars"]
    bpb = state["beats_per_bar"]
    notes = [p for b in bars for p, _ in b["events"] if p is not None]
    pcs = sorted(set((p - state["tonic"]) % 12 for p in notes))

    print("=" * 64)
    print("简谱体检：%s" % args.input)
    print("=" * 64)
    print("头部：1 = %s · %s · %d/4 · BPM = %d"
          % (state["tonic"], "小调" if state["mode"] == "minor" else "大调",
             bpb, state["bpm"]))
    print("小节：%d   主旋音数：%d   密度：%.2f 音/小节"
          % (len(bars), len(notes), len(notes) / max(1, len(bars))))
    if notes:
        names = {0: "C", 1: "C#", 2: "D", 3: "Eb", 4: "E", 5: "F",
                 6: "F#", 7: "G", 8: "Ab", 9: "A", 10: "Bb", 11: "B"}
        lo, hi = min(notes), max(notes)
        print("音域：%s%d – %s%d（跨 %d 半音）"
              % (names[lo % 12], lo // 12 - 1, names[hi % 12], hi // 12 - 1, hi - lo))
    print("相对主音音级：%s" % ",".join(str(x) for x in pcs))

    if r["errors"]:
        print("\n[记号错误] 共 %d 处" % len(r["errors"]))
        for e in r["errors"]:
            print("   第 %d 小节（行 %d）%s：%s" % (e["bar"], e["line"], e["token"], e["msg"]))
    if r["barerrs"]:
        print("\n[小节拍数不符] 共 %d 处（每小节应为 %d 拍）" % (len(r["barerrs"]), bpb))
        for e in r["barerrs"]:
            lab = ("b%02d " % e["label"]) if e["label"] else ""
            print("   %s第 %d 小节：%.2f 拍  | %s |" % (lab, e["bar"], e["total"], e["raw"]))
    # 首尾小节单列（可能合法）
    if bars:
        for i, b in enumerate(bars):
            if i in (0, len(bars) - 1) and abs(b["total"] - bpb) > 1e-6:
                print("\n[首尾小节·不足一拍] 第 %d 小节：%.2f 拍（弱起/收束时可能合法）"
                      % (b["no"], b["total"]))

    ok = not r["errors"] and not r["barerrs"]
    print("\n结论：%s" % ("合格" if ok else
                          ("有记号错误" if r["errors"] else "有错拍小节")))
    if ok:
        return 0
    return 2 if r["errors"] else 1


def _configure_console():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass


def main():
    _configure_console()
    ap = argparse.ArgumentParser(description="简谱（数字记谱）与 MIDI 双向转换器")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add_common(p):
        p.add_argument("--mode", choices=["major", "minor"], default=None,
                       help="调式：major=平行大调记法（默认），minor=小调惯例（3/6/7 对应小调三/六/七级）")
        p.add_argument("--allow-legacy-triplet", action="store_true",
                       help="把 7__6 这类空下划线按三连音解读（默认报错）")
        return p

    p1 = add_common(sub.add_parser("to-midi"))
    p1.add_argument("input"); p1.add_argument("output")
    p1.add_argument("--velocity", type=int, default=80)
    p1.add_argument("--lenient", action="store_true", help="记号/拍数有问题也强行转")
    p1.add_argument("--strict", action="store_true", help="错拍即中止（默认只警告）")
    p1.set_defaults(func=cmd_to_midi)

    p2 = add_common(sub.add_parser("to-jianpu"))
    p2.add_argument("input"); p2.add_argument("output", nargs="?")
    p2.add_argument("--track", type=int, default=0)
    p2.add_argument("--key", default="C")
    p2.add_argument("--format", choices=["d1", "d2"], default="d1",
                    help="d1=传统空格记法（默认）；d2=音高(拍数) 显式时值")
    p2.set_defaults(func=cmd_to_jianpu)

    p3 = add_common(sub.add_parser("to-seed"))
    p3.add_argument("input"); p3.add_argument("output")
    p3.add_argument("--bars", type=int, default=2, help="保留前 N 小节作为 Magenta 种子（默认 2）")
    p3.add_argument("--velocity", type=int, default=80)
    p3.add_argument("--lenient", action="store_true")
    p3.set_defaults(func=cmd_to_seed)

    p4 = add_common(sub.add_parser("check"))
    p4.add_argument("input")
    p4.set_defaults(func=cmd_check)

    args = ap.parse_args()
    if getattr(args, "mode", None) is None:
        args.mode = "major"
    sys.exit(args.func(args) or 0)


if __name__ == "__main__":
    main()
