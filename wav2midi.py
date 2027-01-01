# -*- coding: utf-8 -*-
"""
wav2midi.py — 单旋律（monophonic）音频转 MIDI 工具

把以单声部旋律为主的音频（wav / flac / mp3 等，取决于 librosa 后端）转写为单音轨 .mid。

* 依赖：librosa（pyin 基频估计 + onset_detect 起音检测）、numpy、pretty_midi
* 输出：标准单乐器 .mid（默认 GM program=0，固定力度 velocity=80）

限制：
* 仅单旋律：pyin 每帧只给一个基频，和弦、多声部、鼓与复杂伴奏混音会干扰结果；
  本工具不做声源分离，也不输出多音轨或复音和弦
* 音高取自每个 onset 帧位置的 pyin f0 估计并四舍五入到 12 平均律；
  若 onset 帧落在边界过渡或无声帧（f0 为 NaN），或音高超出 MIDI 21..108，则跳过该 onset
* 音符结束时间取下一个 onset；最后一个音符固定延长 1.0 秒（可能超出音频末尾）
* 默认基频搜索范围 A2..C6（110.0..1046.5 Hz）；同一长音若被检出多个 onset 会被拆成多个音符

用法：
  python wav2midi.py input.wav output.mid
  python wav2midi.py input.wav output.mid --fmin A2 --fmax C6
  python wav2midi.py input.wav output.mid --velocity 64 --program 0
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import librosa
import numpy as np
import pretty_midi


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="wav to monophonic midi")
    ap.add_argument("input_wav", help="path to .wav / .mp3 / .flac")
    ap.add_argument("output_mid", help="path to output .mid")
    ap.add_argument("--sr", type=int, default=22050, help="resample rate (default 22050)")
    ap.add_argument("--fmin", default="A2", help="min f0 note (default A2)")
    ap.add_argument("--fmax", default="C6", help="max f0 note (default C6)")
    ap.add_argument("--velocity", type=int, default=80, help="fixed note velocity (default 80)")
    ap.add_argument("--program", type=int, default=0, help="GM program (default 0=Acoustic Grand Piano)")
    return ap.parse_args()


def to_monophonic_midi(
    input_wav: Path,
    output_mid: Path,
    sr: int = 22050,
    fmin_hz: float = 110.0,
    fmax_hz: float = 1046.5,
    velocity: int = 80,
    program: int = 0,
) -> dict:
    """Transcribe a monophonic audio file to a .mid file. Returns a stats dict."""
    input_wav = Path(input_wav)
    output_mid = Path(output_mid)
    y, loaded_sr = librosa.load(str(input_wav), sr=sr, mono=True)
    duration = len(y) / sr

    # 1. monophonic pitch tracking
    f0, voiced_flag, voiced_prob = librosa.pyin(
        y,
        fmin=fmin_hz,
        fmax=fmax_hz,
        sr=sr,
        frame_length=2048,
        hop_length=256,
    )
    voiced_frames = int(np.sum(~np.isnan(f0)))

    # 2. note onsets
    onset_frames = librosa.onset.onset_detect(y=y, sr=sr, hop_length=256, units="frames")
    onset_times = librosa.frames_to_time(onset_frames, sr=sr, hop_length=256)

    # 3. assemble notes
    pm = pretty_midi.PrettyMIDI()
    inst = pretty_midi.Instrument(program=program, name="melody")
    hop = 256
    notes_added = 0
    skipped = 0
    for i, t in enumerate(onset_times):
        next_t = float(onset_times[i + 1]) if i + 1 < len(onset_times) else float(t) + 1.0
        idx = int(round(t * sr / hop))
        if idx < 0 or idx >= len(f0) or np.isnan(f0[idx]):
            skipped += 1
            continue
        midi_pitch = librosa.hz_to_midi(f0[idx])
        if midi_pitch < 21 or midi_pitch > 108:
            skipped += 1
            continue
        note = pretty_midi.Note(
            velocity=int(velocity),
            pitch=int(round(midi_pitch)),
            start=float(t),
            end=next_t,
        )
        inst.notes.append(note)
        notes_added += 1

    pm.instruments.append(inst)
    output_mid.parent.mkdir(parents=True, exist_ok=True)
    pm.write(str(output_mid))

    # get pitch range for summary
    if inst.notes:
        pitches = [n.pitch for n in inst.notes]
        pmin, pmax = min(pitches), max(pitches)
    else:
        pmin = pmax = -1

    return {
        "duration_sec": round(duration, 2),
        "voiced_frames": voiced_frames,
        "voiced_ratio": round(voiced_frames / max(len(f0), 1), 3),
        "onsets": len(onset_times),
        "notes_added": notes_added,
        "skipped": skipped,
        "pitch_min_midi": pmin,
        "pitch_max_midi": pmax,
        "out_file": str(output_mid),
    }


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    args = parse_args()
    in_wav = Path(args.input_wav)
    if not in_wav.exists():
        print(f"[err] not found: {in_wav}", file=sys.stderr)
        return 1

    out_mid = Path(args.output_mid)
    fmin_hz = librosa.note_to_hz(args.fmin)
    fmax_hz = librosa.note_to_hz(args.fmax)

    print(f"wav2midi  v1.0")
    print(f"  in      = {in_wav}")
    print(f"  out     = {out_mid}")
    print(f"  sr      = {args.sr}")
    print(f"  fmin    = {args.fmin} ({fmin_hz:.1f} Hz)")
    print(f"  fmax    = {args.fmax} ({fmax_hz:.1f} Hz)")
    print(f"  program = {args.program}")
    print(f"  vel     = {args.velocity}")

    stats = to_monophonic_midi(
        in_wav,
        out_mid,
        sr=args.sr,
        fmin_hz=fmin_hz,
        fmax_hz=fmax_hz,
        velocity=args.velocity,
        program=args.program,
    )

    print(f"\n[done] {stats['notes_added']} notes in {stats['duration_sec']}s")
    print(f"  voiced:        {stats['voiced_frames']} frames  ({stats['voiced_ratio']*100:.1f}%)")
    print(f"  onsets:        {stats['onsets']}")
    print(f"  skipped:       {stats['skipped']}")
    print(f"  pitch range:   {stats['pitch_min_midi']} .. {stats['pitch_max_midi']}")
    print(f"  midi file:     {stats['out_file']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
