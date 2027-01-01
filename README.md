# jianpu-midi

Convert **jianpu** (numbered musical notation, 简谱) to and from MIDI files, with an optional helper for monophonic audio-to-MIDI transcription.

This is an independent open-source project and is **not affiliated with, endorsed by, or sponsored by** any company, software vendor, or AI/music service provider.

## What is in this repository

| Path | Description |
|---|---|
| `jianpu_midi.py` | Jianpu parser, jianpu renderer, and multi-subcommand CLI (`to-midi`, `to-jianpu`, `to-seed`, `check`). Pure text parsing does not require `pretty_midi`. |
| `wav2midi.py` | Optional monophonic audio-to-MIDI CLI and Python API (uses `librosa` `pyin` + onset detection, `numpy`, `pretty_midi`). |
| `jianpu_selftest.py` | Standalone 45-item self-check script. Does not import `pretty_midi` or write files; exits `0` when all checks pass. |
| `tests/test_jianpu.py` | `unittest` suite (36 test methods) covering all 45 original self-check assertions plus syntax, API, MIDI round-trip, CLI, and synthetic-audio tests. |
| `requirements.txt` | Core dependency for `.mid` file I/O (`pretty_midi`). |
| `requirements-audio.txt` | Core requirements plus `numpy` and `librosa` for `wav2midi.py` and the full test suite. |
| `pyproject.toml` | Optional `setuptools` package config with `jianpu-midi` and `wav2midi` console commands. |
| `ci/test.yml` | GitHub Actions workflow template (kept outside `.github/workflows/` intentionally; see below). |

No pre-generated `.mid` or audio files are bundled; examples and tests generate their own temporary files.

## Installation

Requires Python 3.10 or newer.

For running scripts directly from a checkout:

```bash
# Core jianpu <-> MIDI commands (text parsing alone needs no packages)
pip install -r requirements.txt

# Also needed for wav2midi.py and for running the full test suite
pip install -r requirements-audio.txt
```

Or install as a package with console entry points:

```bash
pip install .            # installs jianpu-midi command and pretty_midi
pip install ".[audio]"   # also installs numpy/librosa for wav2midi
```

`pip install .` installs both `jianpu-midi` and `wav2midi` scripts, but running `wav2midi` without the audio dependencies raises `ModuleNotFoundError` for `librosa`.

Note on `librosa` startup cost: importing `librosa` and running `pyin` for the first time can take several seconds (or longer on a cold cache) because of numerical imports and `numba` JIT compilation/caching. This is normal.

## Jianpu syntax reference

The notation accepted here is exactly what `jianpu_midi.py` implements.

### Headers and lines

| Element | Syntax and behavior |
|---|---|
| Tonic (key) | `1 = C`, `1 = G`, `1 = F#4`, `1 = Bb`. Optional `#`/`b` and optional octave digits (default octave is 4: `1 = C` means tonic MIDI 60 / C4; `1 = Bb` gives 70). Default is `1 = C` if omitted. |
| Meter | `4/4`, `3/4`, `2/4`, etc. Stored internally as quarter-note beat count `numerator * (4 // denominator)` (see known limitations for `6/8`). Default `4/4` (4 beats per bar). |
| Tempo | `♩ = 90` (also `q = 90`, `Q = 90`, `四分音符 = 90`, or `bpm = 90`, case-insensitive `bpm`). Default `90` BPM. |
| Mode | `mode=major` or `mode=minor` **explicitly written on a header line**, or `--mode major\|minor` on the CLI (default `major`). Writing `(小调)` or the word `小调` in prose/comments does **not** switch mode. |
| Comment lines | Blank lines and lines starting with `#`, `【`, or `[` are skipped. Exception: a line starting with `#` that matches `# 1 = X ...` is still parsed as a header. |
| Header-line rule | A non-`|` line containing `=` (after label stripping) is treated as a header line. |
| Bar lines | Bars must be enclosed in pipe characters: `| 1 2 3 4 | 5 6 7 1 |`. Content outside `| ... |` segments is not parsed as bars, so always wrap bars in `|`. |
| Prose / chord lines | A line that produces zero note/rest events (e.g. `| C | Am | F | G |`) is rolled back completely: no bars added, no errors reported. |

### Notes, octaves, accidentals, and rhythm

Within a bar, space-separated tokens are D1 tokens by default. In D1, one plain digit occupies **1 beat** (one quarter-note beat).

| Feature | Syntax | Meaning |
|---|---|---|
| Scale degrees | `1` `2` `3` `4` `5` `6` `7` | Semitones above tonic in major mode: `0, 2, 4, 5, 7, 9, 11`. In `minor` mode (natural minor scale): `0, 2, 3, 5, 7, 8, 10`, i.e. `3`/`6`/`7` are already the minor third/sixth/seventh. |
| Rests | `0` | Silent event `(None, duration)`. Can take `/`, `//`, `·` or D2 duration like notes. |
| Accidentals | Prefix `#` or `b`, e.g. `#4`, `b7` | Adds `+1` or `-1` semitone to that degree's pitch in the active scale. |
| High octave | Suffix `'` (apostrophe), e.g. `1'`, `1''` | Shifts up 12 semitones per `'`. Combining dot above U+0307 is normalized to `'`. |
| Low octave | Suffix `,` (comma), e.g. `6,`, `1,,` | Shifts down 12 semitones per `,`. Combining dot below U+0323 and combining low line U+0332 are normalized to `,`. |
| Full-width chars | `，` `（` `）` `｜` `＝` full-width space, curly quotes, `–`/`—` | Automatically normalized to half-width equivalents. |
| Beat subdivision | `5_6`, `7_7_6` | Splits 1 beat into N equal slots joined by `_`. Two parts = 0.5 beat each; three parts (`7_7_6`) = triplet, 1/3 beat each; N parts = `1/N` beat each. `/`, `·` on a part multiply that part's slot duration. |
| Short notes | `5/`, `5//` | Each `/` halves the slot duration: standalone `5/` = 0.5 beat (eighth), `5//` = 0.25 beat (sixteenth). Works on rests too (`0/`, `0//`). |
| Dotted notes | `5·`, `5·/` | Multiplies slot duration by 1.5. Uses middle dot `·` (U+00B7), **not** ASCII period `.` (`5.` is a token error). `5·` = 1.5 beats, `5·/` = 0.75 beats. |
| Duration extension | `-` as its own token, e.g. `1 -` or `1 - - -` | Adds 1 beat to the preceding event **in the same bar** (`1 -` = 2 beats). After a rest (`0 -`) it extends the rest. A `-` with no preceding event in the bar only adds `orphan` beats to the bar total, **not** to the MIDI event stream; avoid leading `-` in a bar. |
| D2 explicit duration | `pitch(beats)`, e.g. `6,(1.5) 2(.5) 3(1) 5(1)`, `0(4)` | Directly specifies duration in beats. Can be mixed with D1 tokens in one bar. |
| D2 line tags | `b05 Dm9 | ... | Σ=4拍` | Leading `bNN` label plus the immediately following tag token (e.g. `Dm9`), and `Σ=N拍` summaries, are stripped before parsing. Put a barline or tag right after `bNN` so a real note token is not swallowed by the label pattern. |

### Bar beat validation

`parse_bars` checks that interior bars sum to `beats_per_bar` (tolerance `1e-6`) and stores mismatches in `barerrs`. The **first and last parsed bars** are exempt to allow pickup (anacrusis) and final incomplete bars. Consequence: a piece with only 1 or 2 bars has no interior bars and never reports `barerrs`. Token errors are reported in `errors` (except on lines that produced zero events, which are rolled back).

### Valid example score

```text
1 = G   4/4   ♩ = 100
| 1  3_5  2·  0/ | 5,  0/  1'  5· |
| 7_7_6  6_5  3 - | 0(2) 5(2) |
```

To write in natural minor (here `D` minor, `1 = D` with minor scale intervals):

```text
1 = D   4/4   bpm = 76   mode=minor
| 1  2  3  4 | 5  6  7  1' |
```

For minor mode, remember `3`, `6`, `7` already mean flattened third/sixth/seventh degrees of the parallel major scale (3, 8, 10 semitones above tonic); accidentals adjust from there (`#3` = 4 semitones above tonic).

## Command-line usage

If installed with `pip install .` or `pip install ".[audio]"`, replace `python jianpu_midi.py` with `jianpu-midi` and `python wav2midi.py` with `wav2midi`.

### Jianpu to MIDI (`to-midi`)

```bash
python jianpu_midi.py to-midi score.txt out.mid
python jianpu_midi.py to-midi score.txt out.mid --velocity 90 --mode minor
python jianpu_midi.py to-midi score.txt out.mid --strict
python jianpu_midi.py to-midi score.txt out.mid --lenient
```

- Options: `--velocity` (default `80`), `--mode major|minor`, `--lenient` (convert despite token errors), `--strict` (abort on bar beat mismatches), `--allow-legacy-triplet`.
- Output is one non-drum MIDI instrument (`program=0`, name `JianpuMelody`) with the header tempo written to MIDI tempo metadata.
- Notes are placed end to end by cumulative event beats starting at 0 seconds. Note-off time is **95%** of the nominal duration (`end = start + beats * 60 / bpm * 0.95`), leaving a small articulation gap.
- Token errors abort unless `--lenient` is passed. Bar beat mismatches print a warning (abort with `--strict`); events are still laid out sequentially in the order parsed.
- `to-midi` does not create missing parent directories; choose an existing directory or a filename in the current directory.
- `to-midi` does not write an explicit MIDI time-signature meta event (reloaded files default to 4/4; see Known limitations).

### MIDI to Jianpu (`to-jianpu`)

```bash
python jianpu_midi.py to-jianpu input.mid output.txt
python jianpu_midi.py to-jianpu input.mid output.txt --key G --track 0
python jianpu_midi.py to-jianpu input.mid          # prints to stdout when output omitted
python jianpu_midi.py to-jianpu input.mid out.txt --format d2 --mode minor
```

- Options: `--track` (0-based index among non-drum tracks that contain notes, default `0`), `--key` (default `C`), `--format d1|d2` (default `d1`), `--mode`.
- Tempo comes from the first MIDI tempo event if present, otherwise from tempo estimation (halved while above 160 BPM).
- Notes are snapped to a 0.5-beat grid, or a 0.25-beat grid when an endpoint lies near an odd multiple of 0.25 beat (sixteenth-note grid). Durations smaller than the grid are raised to the grid size. Gaps shorter than a grid cell disappear.
- Cross-bar notes are split at bar lines into separate written notes so each output line is exactly one bar. Chords and overlapping notes are reduced to one note at a time (see Known limitations).
- In `d1` output, two adjacent 0.5-beat notes starting on a whole beat are merged into an `a_b` pair. Long durations are decomposed into `·`, `-`, `/`, `//` tokens. `d2` output writes explicit `pitch(beats)` tokens.
- Output text files are written as UTF-8 with LF line endings.

### Short seed phrase (`to-seed`)

```bash
python jianpu_midi.py to-seed score.txt seed.mid --bars 2 --velocity 80
```

Accumulates whole parsed events (including rests) from the start until at least `bars * beats_per_bar` beats have been collected, then writes a short `.mid` (default instrument name `SeedMelody`, `program=0`, same 95% note length factor). Parent directories of `output` are created automatically. Useful for producing short seed phrases for melody-generation models or loop sketches.

### Score check (`check`)

```bash
python jianpu_midi.py check score.txt
```

Prints header state (tonic MIDI number, mode, meter, BPM), bar count, melody note count and density, pitch range, pitch classes relative to tonic, and any token or bar beat errors.

Exit codes: `0` = no errors; `1` = bar beat mismatches only; `2` = token errors present.

### Audio to MIDI (`wav2midi.py`)

```bash
python wav2midi.py input.wav output.mid
python wav2midi.py input.wav output.mid --fmin A2 --fmax C6 --velocity 64 --program 0
```

Options: `--sr` (resampling rate, default `22050`), `--fmin` (default `A2`, 110 Hz), `--fmax` (default `C6`, 1046.5 Hz), `--velocity` (default `80`), `--program` (General MIDI program number, default `0` = acoustic grand piano). `input_wav` and `output_mid` are both required positional arguments. Missing input exits with status `1`; parent directories of `output_mid` are created automatically.

## Python API

### Text parsing and rendering (no `pretty_midi` needed)

```python
import jianpu_midi as jm

text = "1 = C 4/4 ♩ = 90\n| 1 3_5 2· 0/ |\n"
res = jm.parse_bars(text)
print(res["state"])    # {'tonic': 60, 'beats_per_bar': 4, 'bpm': 90, 'mode': 'major'}
print(res["events"])   # [(60, 1.0), (64, 0.5), (67, 0.5), (62, 1.5), (None, 0.5)]
# res also has 'bars', 'errors', 'barerrs'

events, state = jm.jianpu_to_events(text, mode="major")  # -> ([(pitch|None, beats)], state)

notes = [(0.0, 1.0, 60), (1.0, 0.5, 62), (1.5, 0.5, 64)]
lines = jm.render_jianpu(notes, state, fmt="d1")          # -> list of "| ... |" strings
```

`pretty_midi` is imported lazily only inside the MIDI subcommand handlers (`_load_pm`, `cmd_to_midi`, `cmd_to_seed`), so pure parsing works even when `pretty_midi` is not installed.

### Monophonic audio transcription

```python
from pathlib import Path
import librosa
from wav2midi import to_monophonic_midi

stats = to_monophonic_midi(
    Path("input.wav"), Path("output.mid"),
    sr=22050,
    fmin_hz=librosa.note_to_hz("A2"),
    fmax_hz=librosa.note_to_hz("C6"),
    velocity=80,
    program=0,
)
print(stats)
# {'duration_sec', 'voiced_frames', 'voiced_ratio', 'onsets',
#  'notes_added', 'skipped', 'pitch_min_midi', 'pitch_max_midi', 'out_file'}
```

`input_wav` and `output_mid` accept either `str` or `pathlib.Path`.

## Audio-to-MIDI design and limitations

`wav2midi.py` is a monophonic pitch-tracker-based transcriber, not a general music transcription model:

1. **Monophonic only.** `librosa.pyin` estimates at most one fundamental frequency per frame. Polyphonic chords, multiple melody lines, drums, and heavy accompaniment all interfere with pitch estimation. The script performs no source separation and writes only one instrument track with non-overlapping sequential notes.
2. **Onset-driven note boundaries.** Note starts come from `librosa.onset.onset_detect` with default parameters (`hop_length=256` at `--sr`, ~11.6 ms hop at 22050 Hz). Spurious onsets split one held note into repeated notes of the same pitch; missed onsets merge notes. A clear amplitude envelope or short gap between notes helps onset detection on clean synthetic or solo signals.
3. **Pitch sampled at the onset frame.** For each onset time `t`, pitch is read from the single `pyin` frame at index `round(t * sr / 256)` — not from a median over the note body. Onset frames near transitions or attacks can yield an inaccurate pitch or `NaN`. Onsets whose frame has `NaN` pitch or MIDI pitch outside `21..108` are skipped (`skipped` counter in stats). All pitches are rounded to equal-tempered integer MIDI notes (no pitch bends).
4. **Note ends.** A note's `end` is set to the next onset time. The last note's `end` is its own `start + 1.0` seconds, which can extend past the audio duration.
5. **Equal temperament and fixed velocity.** Every note gets the fixed `--velocity` and `--program`. Expressive timing, swing, dynamics, and microtonal inflections are not modeled.
6. **Input formats.** Audio is loaded mono at `--sr` via `librosa.load(..., sr=sr, mono=True)`. Format support depends on the installed `librosa` audio backend (PCM WAV works everywhere; compressed formats depend on backend codecs).

## Known limitations of jianpu <-> MIDI conversion

- **Monophonic score stream.** Parsing produces a single sequence of `(pitch|None, beats)` events. `to-jianpu` only converts one instrument track per run (`--track`); simultaneous or overlapping notes in that track are collapsed to a single melodic line.
- **`--key` uses only the first letter.** `to-jianpu` computes tonic from `TONIC[key[0].upper()]` (`C`=60 ... `B`=71). Passing `--key F#` or `--key Bb` does not shift tonic by `#`/`b` in pitch calculation (it computes for `F` or `B`), although the raw string is printed in the header. Use natural key letters (`C D E F G A B`) with `--key` and set tonic accidentals via `1 = X#` in jianpu text instead.
- **Meter model is integer quarter-note beats.** `beats_per_bar = numerator * (4 // denominator)`. Compound meters with denominator 8 such as `6/8` compute `4 // 8 = 0` beats per bar and are not supported meaningfully. Use quarter-note-based meters (`4/4`, `3/4`, `2/4`) or explicitly set `--format d2` durations and interpret beats yourself.
- **Time signatures and key signatures in MIDI.** `to-midi` writes tempo and notes but no explicit time-signature or key-signature meta event; the key is only implied by pitches. `to-jianpu` uses `--key` (default `C`) for tonic and the first MIDI time signature if present (otherwise 4/4), so non-4/4 scores need the matching MIDI time signature or manual interpretation on the way back.
- **Grid quantization loses triplets on import.** `to-midi` converts `7_7_6` triplets into exact 1/3-beat durations in MIDI, but `to-jianpu` snaps notes to a 0.25 or 0.5 beat grid and does not emit triplet notation.
- **Cross-bar notes become separate notes on re-parse.** When `to-jianpu` splits a sustained note across a bar line, both segments are written as attack notes (no tie-merging on re-import). Similarly, `to-midi` extends `-` within a bar into one longer event, but a `-` at the start of a bar has no preceding event to extend and contributes no duration to MIDI.
- **Scale and chromatic spelling.** Major mode spells black keys with sharps (`#1`, `#2`, `#4`, `#5`, `#6`); minor mode uses a fixed mapping relative to tonic (`0->1, 1->#1, 2->2, 3->3, 4->#3, 5->4, 6->#4, 7->5, 8->6, 9->#6, 10->7, 11->#7`). Harmonic/melodic minor, enharmonic spelling preferences, and slur/tie curves are not modeled.

## Running the tests

Install all test dependencies first (the suite includes audio tests and runs without skipping):

```bash
pip install -r requirements-audio.txt
python -m unittest discover -s tests -v
```

Expected result: `Ran 36 tests ... OK` (0 skipped; MIDI round-trip and both `wav2midi` audio tests execute for real).

You can also run the lightweight standalone self-check (45 checks, no `pretty_midi` required, writes nothing to disk):

```bash
python jianpu_selftest.py
```

It prints `通过 45 / 45` and exits with code `0` on success (`1` on failure).

All test artifacts (`.txt`, `.wav`, `.mid`) are created inside system temporary directories via `tempfile.TemporaryDirectory()` and removed automatically after each test.

### CI workflow file location

`ci/test.yml` is a GitHub Actions workflow definition. It is placed under `ci/` deliberately so that pushing this repository does not require a token with GitHub's `workflow` OAuth scope. If you want GitHub Actions to run it, move or copy `ci/test.yml` to `.github/workflows/test.yml` in your own repository using an account/token that has workflow permission. It installs `requirements.txt` and `requirements-audio.txt`, runs `python -m unittest discover -s tests -v`, and runs `python jianpu_selftest.py`.

## License

MIT License — Copyright (c) 2027 kimfirefly. See `LICENSE`.
