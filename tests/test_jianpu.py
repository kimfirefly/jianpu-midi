#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""unittest suite for jianpu_midi and wav2midi.

Includes all 45 original selftest assertions (tagged below as ``[check N]``
for N = 1..45), MIDI file round-trip tests, CLI subcommand tests, and
synthetic sine-wave audio transcription tests. No tests are skipped: the
audio tests require numpy, librosa and pretty_midi (requirements-audio.txt).

Run from repository root:
    python -m unittest discover -s tests -v
"""
import os
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import librosa
import numpy as np
import pretty_midi

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import jianpu_midi as J  # noqa: E402
import wav2midi  # noqa: E402


def pitches(res):
    return [p for b in res["bars"] for p, _ in b["events"] if p is not None]


def totals(res):
    return [b["total"] for b in res["bars"]]


class TestNormalization(unittest.TestCase):
    def test_combining_marks(self):
        n = J.normalize_text("6\u0323 1\u0307 2\u0332 ，（1）｜")
        self.assertIn("6,", n)                                  # [check 1]
        self.assertIn("1'", n)                                  # [check 2]
        self.assertIn("2,", n)                                  # [check 3]

    def test_fullwidth_punctuation(self):
        n = J.normalize_text("6\u0323 1\u0307 2\u0332 ，（1）｜")
        self.assertTrue("," in n and "(" in n and "|" in n)     # [check 4]


class TestD1Parsing(unittest.TestCase):
    def test_quarter_and_eighth_pair(self):
        r = J.parse_bars("1 = C  4/4  ♩ = 90\n| 3  5_6  5  3 |")
        self.assertAlmostEqual(r["bars"][0]["total"], 4.0, places=9)   # [check 5]
        self.assertEqual(len(pitches(r)), 5)                           # [check 6]

    def test_dash_extends_previous_note(self):
        r = J.parse_bars("1 = C 4/4\n| 1  -  1  - |")
        self.assertAlmostEqual(r["bars"][0]["total"], 4.0, places=9)   # [check 7]
        self.assertEqual([d for _, d in r["events"]], [2.0, 2.0])

    def test_rest_zero(self):
        r = J.parse_bars("1 = C 4/4\n| 0 0 0 0 |")
        ok = abs(r["bars"][0]["total"] - 4.0) < 1e-9 and len(pitches(r)) == 0
        self.assertTrue(ok)                                            # [check 8]
        self.assertEqual(r["events"], [(None, 1.0)] * 4)

    def test_triplet_subdivision(self):
        r = J.parse_bars("1 = C 4/4\n| 7_7_6  7  - |")
        self.assertAlmostEqual(r["bars"][0]["total"], 3.0, places=9)   # [check 9]
        self.assertEqual(len(pitches(r)), 4)                           # [check 10]


class TestD2Dialect(unittest.TestCase):
    def test_d2_bar_line_with_labels(self):
        r = J.parse_bars("1 = F4 4/4 ♩=76\nb05  Dm9   | 6,(1.5) 2(.5) 3(1) 5(1) | Σ=4拍")
        self.assertEqual(len(r["bars"]), 1)                            # [check 11]
        self.assertAlmostEqual(r["bars"][0]["total"], 4.0, places=9)   # [check 12]
        self.assertEqual(len(r["errors"]), 0)                          # [check 13]
        self.assertEqual(len(pitches(r)), 4)                           # [check 14]
        self.assertEqual(r["state"]["tonic"], 65)                      # [check 15]
        self.assertEqual(r["state"]["bpm"], 76)                        # [check 16]

    def test_d2_rest(self):
        r = J.parse_bars("1 = F4 4/4\nb01  Dm9 | 0(4) | Σ=4拍")
        ok = abs(r["bars"][0]["total"] - 4.0) < 1e-9 and len(pitches(r)) == 0
        self.assertTrue(ok)                                            # [check 17]
        self.assertEqual(r["events"], [(None, 4.0)])


class TestBarValidation(unittest.TestCase):
    def test_wrong_meter_bar_detected(self):
        r = J.parse_bars("1 = C 4/4\n| 1 2 3 4 | 2· 3 2 1 | 1 2 3 4 |")
        self.assertEqual(len(r["barerrs"]), 1)                         # [check 18]
        self.assertTrue(r["barerrs"] and r["barerrs"][0]["bar"] == 2)  # [check 19]
        self.assertAlmostEqual(r["barerrs"][0]["total"], 4.5, places=6)

    def test_valid_bars_no_errors(self):
        r = J.parse_bars("1 = C 4/4\n| 1 2 3 4 | 1 2 3 4 |")
        self.assertEqual(len(r["barerrs"]), 0)                         # [check 20]

    def test_first_last_bar_exempt(self):
        r = J.parse_bars("1 = C 4/4\n| 1 2 3 | 1 2 3 4 |")
        self.assertEqual(len(r["barerrs"]), 0)                         # [check 21]


class TestTokenErrors(unittest.TestCase):
    def test_empty_underscore_rejected(self):
        r = J.parse_bars("1 = C 4/4\n| 7__6  7  - |")
        self.assertEqual(len(r["errors"]), 1)                          # [check 22]
        self.assertIn("7_7_6", r["errors"][0]["msg"])                  # [check 23]

    def test_allow_legacy_triplet_flag(self):
        r = J.parse_bars("1 = C 4/4\n| 7__6  7  - |", allow_legacy_triplet=True)
        self.assertEqual(len(r["errors"]), 0)                          # [check 24]


class TestHeaderParsing(unittest.TestCase):
    def test_header_in_comment_line(self):
        r = J.parse_bars("# 《某曲》\n# 1 = G   4/4   ♩ = 142   · 40 小节\n| 1 2 3 4 |")
        ok = r["state"]["tonic"] == 67 and r["state"]["bpm"] == 142
        self.assertTrue(ok)                                            # [check 25]

    def test_normal_header(self):
        r = J.parse_bars("1 = C 4/4 ♩ = 84\n| 1 2 3 4 |")
        ok = r["state"]["tonic"] == 60 and r["state"]["bpm"] == 84
        self.assertTrue(ok)                                            # [check 26]

    def test_explicit_mode_minor(self):
        r = J.parse_bars("1 = D 4/4 ♩ = 124 mode=minor\n| 1 2 3 4 |")
        self.assertEqual(r["state"]["mode"], "minor")                  # [check 27]

    def test_prose_minor_word_does_not_switch_mode(self):
        r = J.parse_bars("# 1 = G 4/4 ♩=142 · 小调（6 为主音 = E 小调）\n| 1 2 3 4 |")
        self.assertEqual(r["state"]["mode"], "major")                  # [check 28]


class TestProseLines(unittest.TestCase):
    def test_chord_progression_line_skipped(self):
        r = J.parse_bars("1 = C 4/4\n| C | Am | F | G |\n| 1 2 3 4 |")
        self.assertEqual(len(r["bars"]), 1)                            # [check 29]
        self.assertEqual(len(r["errors"]), 0)                          # [check 30]
        self.assertEqual(pitches(r), [60, 62, 64, 65])


class TestMinorMode(unittest.TestCase):
    def test_major_table_regression_lock(self):
        expected = {0: "1", 2: "2", 4: "3", 5: "4", 7: "5", 9: "6", 11: "7",
                    1: "#1", 3: "#2", 6: "#4", 8: "#5", 10: "#6"}
        self.assertEqual(expected, J.DEGREE_MAJOR)                     # [check 31]

    def test_minor_degree_table(self):
        minor = J.DEGREE_MINOR
        self.assertEqual(minor[3], "3")                                # [check 32]
        self.assertEqual(minor[8], "6")                                # [check 33]
        self.assertEqual(minor[10], "7")                               # [check 34]
        self.assertEqual(minor[6], "#4")                               # [check 35]

    def test_minor_pitch_calculation(self):
        p1 = J._pitch_of("", 3, "", {"tonic": 62}, J.SCALE_MINOR)
        self.assertEqual(p1, 65)                                       # [check 36]
        p2 = J._pitch_of("", 4, "", {"tonic": 60}, J.SCALE_MAJOR)
        self.assertEqual(p2, 65)                                       # [check 37]


class TestRendering(unittest.TestCase):
    NOTES = [(0, 1.0, 60), (1, 0.5, 62), (1.5, 0.5, 64), (2, 1.5, 65),
             (3.5, 0.5, 67), (4, 2.0, 69), (6, 0.25, 71), (6.25, 0.25, 72),
             (6.5, 1.5, 72), (8, 4.0, 60)]
    STATE = {"tonic": 60, "beats_per_bar": 4, "bpm": 90, "mode": "major"}

    def _check_render(self, fmt):
        lines = J.render_jianpu(self.NOTES, self.STATE, fmt=fmt)
        bad = []
        for i, ln in enumerate(lines):
            rr = J.parse_bars(ln + "\n")
            if rr["bars"] and abs(rr["bars"][0]["total"] - 4) > 1e-9:
                bad.append(i + 1)
        rr = J.parse_bars("\n".join(lines))
        got = pitches(rr)
        self.assertEqual(bad, [])
        self.assertEqual(got, [n[2] for n in self.NOTES])

    def test_render_d1(self):
        self._check_render("d1")                                       # [check 38][check 39]

    def test_render_d2(self):
        self._check_render("d2")                                       # [check 40][check 41]

    def test_cross_bar_long_note_split(self):
        lines = J.render_jianpu([(0, 6.0, 60), (6, 2.0, 62)], self.STATE, fmt="d1")
        rr = [J.parse_bars(l + "\n")["bars"][0]["total"] for l in lines]
        self.assertTrue(all(abs(t - 4) < 1e-9 for t in rr))            # [check 42]


class TestCompatibilityAPI(unittest.TestCase):
    def test_has_jianpu_to_events(self):
        self.assertTrue(hasattr(J, "jianpu_to_events"))                # [check 43]

    def test_returns_events_and_state(self):
        ev, state = J.jianpu_to_events("1 = C 4/4 ♩ = 84\n| 3  5_6  5  3 |")
        self.assertTrue(isinstance(ev, list) and isinstance(state, dict))  # [check 44]

    def test_event_tuple_shape(self):
        ev, _ = J.jianpu_to_events("1 = C 4/4 ♩ = 84\n| 3  5_6  5  3 |")
        ok = len(ev) == 5 and isinstance(ev[0], tuple) and len(ev[0]) == 2
        self.assertTrue(ok)                                            # [check 45]


class TestAdditionalSyntax(unittest.TestCase):
    def test_dotted_slash_accidental_octave_tokens(self):
        r = J.parse_bars("1 = C 4/4\n| #4/ b7// 1'' 6,, 0·/ |")
        expected = [(66, 0.5), (70, 0.25), (84, 1.0), (45, 1.0), (None, 0.75)]
        self.assertEqual(r["errors"], [])
        self.assertEqual([(p, round(d, 4)) for p, d in r["events"]], expected)

    def test_tempo_and_meter_header_variants(self):
        r = J.parse_bars("1 = D 3/4 bpm = 120\n| 1 2 3 |")
        self.assertEqual(r["state"]["tonic"], 62)
        self.assertEqual(r["state"]["bpm"], 120)
        self.assertEqual(r["state"]["beats_per_bar"], 3)
        self.assertEqual(r["barerrs"], [])
        r2 = J.parse_bars("1 = C 4/4 四分音符 = 88\n| 1 2 3 4 |")
        self.assertEqual(r2["state"]["bpm"], 88)

    def test_accidental_tonic_headers(self):
        self.assertEqual(J.parse_bars("1 = F#4\n| 1 |")["state"]["tonic"], 66)
        self.assertEqual(J.parse_bars("1 = Bb\n| 1 |")["state"]["tonic"], 70)

    def test_pure_parsing_without_pretty_midi(self):
        code = (
            "import sys\n"
            "class Blocker:\n"
            "    def find_spec(self, fullname, path=None, target=None):\n"
            "        if fullname == 'pretty_midi' or fullname.startswith('pretty_midi.'):\n"
            "            raise ImportError('pretty_midi blocked in this test')\n"
            "        return None\n"
            "sys.meta_path.insert(0, Blocker())\n"
            "import jianpu_midi as J\n"
            "r = J.parse_bars('1 = C 4/4\\n| 1 3_5 2 1 |')\n"
            "assert len(r['events']) == 5, r['events']\n"
            "lines = J.render_jianpu([(0, 1.0, 60), (1, 1.0, 62)], r['state'])\n"
            "assert len(lines) == 1, lines\n"
            "assert 'pretty_midi' not in sys.modules\n"
            "print('PURE_PARSE_OK')\n"
        )
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8",
                   PYTHONPATH=str(ROOT))
        proc = subprocess.run([sys.executable, "-B", "-c", code],
                              cwd=str(ROOT), env=env, capture_output=True,
                              text=True, encoding="utf-8", timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("PURE_PARSE_OK", proc.stdout)


def run_cli(script, *args, timeout=120):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    cmd = [sys.executable, "-B", str(ROOT / script)] + [str(a) for a in args]
    return subprocess.run(cmd, env=env, capture_output=True, text=True,
                          encoding="utf-8", timeout=timeout)



class TestMidiRoundTrip(unittest.TestCase):
    SCORE = "1 = G   4/4   ♩ = 100\n| 1  3_5  2·  0/ |\n| 5,  0/  1'  5· |\n"
    EXPECTED_PITCHES = [67, 71, 74, 69, 62, 79, 74]
    EXPECTED_STARTS_BEATS = [0.0, 1.0, 1.5, 2.0, 4.0, 5.5, 6.5]
    EXPECTED_DURS_BEATS = [1.0, 0.5, 0.5, 1.5, 1.0, 1.0, 1.5]

    def test_midi_file_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            score = tmp / "score.txt"
            mid = tmp / "melody.mid"
            back = tmp / "back.txt"
            back_d2 = tmp / "back_d2.txt"
            score.write_text(self.SCORE, encoding="utf-8")

            p1 = run_cli("jianpu_midi.py", "to-midi", score, mid, "--velocity", "80")
            self.assertEqual(p1.returncode, 0, p1.stdout + p1.stderr)
            self.assertTrue(mid.is_file())

            pm = pretty_midi.PrettyMIDI(str(mid))
            self.assertEqual(len(pm.instruments), 1)
            inst = pm.instruments[0]
            notes = sorted(inst.notes, key=lambda n: n.start)
            self.assertEqual(len(notes), 7)
            beat_s = 60.0 / 100.0
            self.assertEqual([n.pitch for n in notes], self.EXPECTED_PITCHES)
            for n, sb, db in zip(notes, self.EXPECTED_STARTS_BEATS, self.EXPECTED_DURS_BEATS):
                self.assertAlmostEqual(n.start / beat_s, sb, delta=0.01)
                self.assertAlmostEqual((n.end - n.start) / beat_s, 0.95 * db, delta=0.01)
                self.assertEqual(n.velocity, 80)
            tempi = pm.get_tempo_changes()[1]
            self.assertAlmostEqual(float(tempi[0]), 100.0, delta=0.5)
            ts = pm.time_signature_changes[0]
            self.assertEqual((ts.numerator, ts.denominator), (4, 4))

            p2 = run_cli("jianpu_midi.py", "to-jianpu", mid, back, "--key", "G")
            self.assertEqual(p2.returncode, 0, p2.stdout + p2.stderr)
            text = back.read_text(encoding="utf-8")
            header = text.splitlines()[0]
            self.assertIn("1 = G", header)
            self.assertIn("4/4", header)
            self.assertIn("100", header)
            r2 = J.parse_bars(text)
            self.assertEqual(r2["errors"], [])
            self.assertEqual(r2["barerrs"], [])
            self.assertEqual(r2["state"]["tonic"], 67)
            self.assertEqual(len(r2["bars"]), 2)
            self.assertEqual(pitches(r2), self.EXPECTED_PITCHES)
            got_ev = [(p, round(d, 4)) for p, d in r2["events"]]
            expected_ev = [(67, 1.0), (71, 0.5), (74, 0.5), (69, 1.5), (None, 0.5),
                           (62, 1.0), (None, 0.5), (79, 1.0), (74, 1.5)]
            self.assertEqual(got_ev, expected_ev)

            p3 = run_cli("jianpu_midi.py", "to-jianpu", mid, back_d2,
                         "--key", "G", "--format", "d2")
            self.assertEqual(p3.returncode, 0, p3.stdout + p3.stderr)
            rd2 = J.parse_bars(back_d2.read_text(encoding="utf-8"))
            self.assertEqual(pitches(rd2), self.EXPECTED_PITCHES)
            d2_durs = [round(d, 4) for p, d in rd2["events"] if p is not None]
            self.assertEqual(d2_durs, self.EXPECTED_DURS_BEATS)

    def test_to_seed_subcommand(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            score = tmp / "score.txt"
            seed = tmp / "nested" / "seed.mid"
            score.write_text(self.SCORE, encoding="utf-8")
            proc = run_cli("jianpu_midi.py", "to-seed", score, seed, "--bars", "1")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue(seed.is_file())
            pm = pretty_midi.PrettyMIDI(str(seed))
            notes = pm.instruments[0].notes
            self.assertEqual(len(notes), 4)
            self.assertLessEqual(max(n.end for n in notes), 2.4)

    def test_check_subcommand_exit_codes(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            cases = [
                ("ok.txt", "1 = C 4/4\n| 1 2 3 4 | 5 6 7 1 | 1 - - - |\n", 0),
                ("meter.txt", "1 = C 4/4\n| 1 2 3 4 | 1 2 3 | 1 2 3 4 |\n", 1),
                ("token.txt", "1 = C 4/4\n| 1 2 3 4 | 7__6 7 - | 1 2 3 4 |\n", 2),
            ]
            for name, text, expected_rc in cases:
                f = tmp / name
                f.write_text(text, encoding="utf-8")
                with self.subTest(case=name):
                    proc = run_cli("jianpu_midi.py", "check", f)
                    self.assertEqual(proc.returncode, expected_rc,
                                     proc.stdout + proc.stderr)


def write_sine_melody(path, sr=22050):
    """Write C4-E4-G4-A4 sine notes (0.4s each, 30ms fades, 80ms gaps) as mono WAV."""
    freqs = [261.63, 329.63, 392.00, 440.00]  # MIDI 60, 64, 67, 69
    chunks = []
    for f in freqs:
        n = int(0.4 * sr)
        t = np.arange(n, dtype=np.float64) / sr
        sig = 0.5 * np.sin(2.0 * np.pi * f * t)
        fade = int(0.03 * sr)
        env = np.ones(n, dtype=np.float64)
        env[:fade] = np.linspace(0.0, 1.0, fade)
        env[-fade:] = np.linspace(1.0, 0.0, fade)
        seg = sig * env
        chunks.append(np.concatenate([seg, np.zeros(int(0.08 * sr))]))
    y = np.concatenate(chunks)
    pcm = np.clip(y * 32767.0, -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


class TestWav2Midi(unittest.TestCase):
    def _assert_expected_melody(self, mid_path, velocity=None):
        self.assertTrue(mid_path.is_file(), f"missing midi: {mid_path}")
        pm = pretty_midi.PrettyMIDI(str(mid_path))
        self.assertEqual(len(pm.instruments), 1)
        notes = sorted(pm.instruments[0].notes, key=lambda n: n.start)
        self.assertTrue(notes)
        found = [n.pitch for n in notes]
        expected = [60, 64, 67, 69]  # C4, E4, G4, A4
        self.assertTrue(set(expected).issubset(set(found)),
                        f"expected pitches {expected} missing from {found}")
        self.assertGreaterEqual(min(found), 60)
        self.assertLessEqual(max(found), 69)
        first_idx = [found.index(p) for p in expected]
        self.assertEqual(first_idx, sorted(first_idx), f"pitch order off: {found}")
        if velocity is not None:
            for n in notes:
                self.assertEqual(n.velocity, velocity)

    def test_to_monophonic_midi_function(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            wav_path = tmp / "melody.wav"
            out_mid = tmp / "sub" / "from_func.mid"
            write_sine_melody(wav_path, sr=22050)
            stats = wav2midi.to_monophonic_midi(
                str(wav_path), out_mid, sr=22050, velocity=70, program=2)
            self.assertTrue(out_mid.is_file())
            self.assertGreater(stats["notes_added"], 0)
            self.assertAlmostEqual(stats["duration_sec"], 1.92, delta=0.05)
            pm = pretty_midi.PrettyMIDI(str(out_mid))
            self.assertEqual(pm.instruments[0].program, 2)
            self._assert_expected_melody(out_mid, velocity=70)

    def test_wav2midi_cli(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            wav_path = tmp / "melody.wav"
            out_mid = tmp / "from_cli.mid"
            write_sine_melody(wav_path, sr=22050)
            proc = run_cli("wav2midi.py", wav_path, out_mid, "--sr", "22050",
                           timeout=300)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self._assert_expected_melody(out_mid, velocity=80)


if __name__ == "__main__":
    unittest.main()
