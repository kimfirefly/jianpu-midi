# jianpu-midi

将**简谱**（数字记谱法，jianpu）与 MIDI 文件双向转换，并附带一个可选的单旋律音频转 MIDI 工具。

本项目为独立开源项目，**与任何公司、软件厂商或 AI/音乐服务平台均无隶属、授权或赞助关系**。

## 仓库内容

| 路径 | 说明 |
|---|---|
| `jianpu_midi.py` | 简谱解析器、简谱渲染器与多子命令 CLI（`to-midi`、`to-jianpu`、`to-seed`、`check`）。纯文本解析不依赖 `pretty_midi`。 |
| `wav2midi.py` | 可选的单旋律音频转 MIDI 命令行与 Python API（使用 `librosa` 的 `pyin` 基频估计与起音检测、`numpy`、`pretty_midi`）。 |
| `jianpu_selftest.py` | 独立 45 项自检脚本。不导入 `pretty_midi`、不写盘；全部通过时退出码为 `0`。 |
| `tests/test_jianpu.py` | `unittest` 测试（36 个测试方法），完整收录原 45 项自检断言，并增加语法、API、MIDI 文件往返、CLI 与合成音频测试。 |
| `requirements.txt` | 核心依赖，用于 `.mid` 文件读写（`pretty_midi`）。 |
| `requirements-audio.txt` | 核心依赖加 `numpy` 与 `librosa`，供 `wav2midi.py` 和完整测试套件使用。 |
| `pyproject.toml` | 可选的 `setuptools` 打包配置，提供 `jianpu-midi` 与 `wav2midi` 命令行入口。 |
| `ci/test.yml` | GitHub Actions workflow 模板（有意放在 `.github/workflows/` 之外，原因见下文）。 |

仓库不附带预生成的 `.mid` 或音频文件；示例与测试均在运行时生成临时文件。

## 安装

需要 Python 3.10 或更高版本。

直接在源码目录运行脚本：

```bash
# 核心简谱 <-> MIDI 功能（纯文本解析本身无需第三方包）
pip install -r requirements.txt

# 运行 wav2midi.py 及完整测试套件还需要：
pip install -r requirements-audio.txt
```

或作为包安装并注册命令行入口：

```bash
pip install .            # 安装 jianpu-midi 命令与 pretty_midi
pip install ".[audio]"   # 额外安装 numpy/librosa，供 wav2midi 使用
```

注意：`pip install .` 会同时注册 `jianpu-midi` 和 `wav2midi` 两个命令，但如果没有安装 audio 额外依赖就运行 `wav2midi`，会因找不到 `librosa` 而报 `ModuleNotFoundError`。

关于 `librosa` 首次导入耗时：导入 `librosa` 以及首次运行 `pyin` 时，数值库导入和 `numba` JIT 编译/缓存可能需要几秒甚至更久（冷缓存时更长），属正常现象，后续调用通常会快很多。

## 简谱语法速查

以下语法均与 `jianpu_midi.py` 的实际解析代码一致。

### 头部与行规则

| 元素 | 语法与行为 |
|---|---|
| 调号（主音） | `1 = C`、`1 = G`、`1 = F#4`、`1 = Bb`。支持 `#`/`b` 升降号与可选八度数字（省略八度时默认八度为 4，例如 `1 = C` 主音为 MIDI 60 / C4；`1 = Bb` 为 70）。不写头部默认 `1 = C`。 |
| 拍号 | `4/4`、`3/4`、`2/4` 等。内部按四分音符拍数换算：`分子 * (4 // 分母)`（`6/8` 等分母为 8 的情况见“已知限制”）。默认 `4/4`（每小节 4 拍）。 |
| 速度 | `♩ = 90`（也支持 `q = 90`、`Q = 90`、`四分音符 = 90` 或 `bpm = 90`，`bpm` 大小写不限）。默认 `90` BPM。 |
| 调式 | 必须在头部行显式写 `mode=major` 或 `mode=minor`，或使用 CLI 参数 `--mode major\|minor`（默认 `major`）。仅在文中写 `(小调)` 或“小调”二字**不会**触发切换。 |
| 注释行 | 空行以及以 `#`、`【`、`[` 开头的行会被跳过。例外：以 `#` 开头但严格形如 `# 1 = X ...` 的行仍会被当作头部解析。 |
| 头部行判定 | 剥离行内标签后，不以 `|` 开头且包含 `=` 的行按头部行处理。 |
| 小节竖线 | 小节必须包在竖线内：`| 1 2 3 4 | 5 6 7 1 |`。竖线片段之外的内容不会被解析为小节，因此请始终用 `|` 包住小节。 |
| 散文/和弦走向行 | 整行没有产生任何音符或休止事件时（例如 `| C | Am | F | G |`），该行会整行回滚：既不计入小节，也不报错。 |

### 音符、八度、升降与节奏

小节内用空格分隔的记号默认按 D1 规则解析：一个不带后缀的音级记号占 **1 拍**（以四分音符为 1 拍）。

| 特性 | 写法 | 含义 |
|---|---|---|
| 音级 | `1` `2` `3` `4` `5` `6` `7` | 大调模式相对主音的半音偏移为 `0, 2, 4, 5, 7, 9, 11`；`minor`（自然小调）模式为 `0, 2, 3, 5, 7, 8, 10`，即 `3`/`6`/`7` 本身就是小调的三级/六级/七级音。 |
| 休止符 | `0` | 静音事件 `(None, 拍数)`。与音符一样可以带 `/`、`//`、`·`，或写成 D2 拍数。 |
| 升降号 | 前缀 `#` 或 `b`，如 `#4`、`b7` | 在当前调式音级半音数基础上再加 `+1` 或 `-1` 个半音。 |
| 高八度 | 后缀英文单引号 `'`（撇号），如 `1'`、`1''` | 每多一个 `'` 升高 12 半音。组合上点符号（U+0307）会自动归一化为 `'`。 |
| 低八度 | 后缀逗号 `,`，如 `6,`、`1,,` | 每多一个 `,` 降低 12 半音。组合下点（U+0323）与组合下划线（U+0332）都会归一化为 `,`。 |
| 全角符号 | `，` `（` `）` `｜` `＝` 全角空格、弯引号、`–`/`—` | 自动归一化为对应半角符号。 |
| 拍内均分 | `5_6`、`7_7_6` | 用 `_` 连接 N 个部分，把 1 拍均分为 N 格：两枚各 0.5 拍；三枚（`7_7_6`）为三连音、各 1/3 拍；N 枚各 `1/N` 拍。某一枚上的 `/` 或 `·` 作用于它所在的这一格时值。 |
| 短音符 | `5/`、`5//` | 每个 `/` 把所在格时值减半：单独的 `5/` = 0.5 拍（八分音符），`5//` = 0.25 拍（十六分音符）。休止符同理（`0/`、`0//`）。 |
| 附点 | `5·`、`5·/` | 所在格时值乘以 1.5。必须使用间隔号 `·`（U+00B7），**不是**英文句点 `.`（写 `5.` 会报记号错误）。`5·` = 1.5 拍，`5·/` = 0.75 拍。 |
| 延音线 | 独立的 `-` 记号，如 `1 -` 或 `1 - - -` | 给**同一小节内**的前一个事件增加 1 拍（`1 -` 合计 2 拍），跟在休止符后（`0 -`）则延长休止。若小节开头没有前置事件，`-` 只会把拍数计入该小节 `total`（用于拍数检查），**不会**进入 MIDI 事件流；请避免在小节开头写 `-`。 |
| D2 显式时值 | `音高(拍数)`，如 `6,(1.5) 2(.5) 3(1) 5(1)`、`0(4)` | 直接指定拍数，不走 D1 后缀规则；可在同一小节里与 D1 记号混写。 |
| D2 行内标签 | `b05 Dm9 | ... | Σ=4拍` | 行首 `bNN` 标签连同紧跟的一个标签词（如 `Dm9`），以及 `Σ=N拍` 汇总标注，会在解析前剥离。写 `bNN` 时请让它后面紧跟一个和弦名/说明词或竖线，避免标签正则把第一个音符记号一起吞掉。 |

### 小节拍数校验

`parse_bars` 会检查中间小节的拍数总和是否等于 `beats_per_bar`（容差 `1e-6`），不符的记录放入 `barerrs`。**第一个与最后一个解析出的小节豁免**（用于容纳弱起与末尾不完整小节）。因此：只有 1 或 2 个小节的片段没有中间小节，永远不会报 `barerrs`。记号级错误记录在 `errors`（但整行零事件的散文行会连同报错一起回滚）。

### 有效示例

大调示例（每小节严格 4 拍）：

```text
1 = G   4/4   ♩ = 100
| 1  3_5  2·  0/ | 5,  0/  1'  5· |
| 7_7_6  6_5  3 - | 0(2) 5(2) |
```

自然小调示例（`1 = D` 配 `mode=minor`）：

```text
1 = D   4/4   bpm = 76   mode=minor
| 1  2  3  4 | 5  6  7  1' |
```

小调模式下，`3`、`6`、`7` 已经代表平行大调的降三/降六/降七级（相对主音 3、8、10 个半音），升降号在此基础上再偏移（例如 `#3` 为主音上方 4 个半音）。

## 命令行用法

如果通过 `pip install .` 或 `pip install ".[audio]"` 安装，可以把下面的 `python jianpu_midi.py` 换成 `jianpu-midi`，把 `python wav2midi.py` 换成 `wav2midi`。

### 简谱转 MIDI（`to-midi`）

```bash
python jianpu_midi.py to-midi score.txt out.mid
python jianpu_midi.py to-midi score.txt out.mid --velocity 90 --mode minor
python jianpu_midi.py to-midi score.txt out.mid --strict
python jianpu_midi.py to-midi score.txt out.mid --lenient
```

- 参数：`--velocity`（默认 `80`）、`--mode major|minor`、`--lenient`（有记号错误也强行转换）、`--strict`（错拍小节直接中止）、`--allow-legacy-triplet`。
- 输出为一个非鼓乐器轨（`program=0`，轨道名 `JianpuMelody`），并把头部速度写入 MIDI 速度元事件。
- 音符按事件拍数从第 0 秒依次首尾相接排布。音符结束时间取名义时值的 **95%**（`end = start + beats * 60 / bpm * 0.95`），留出少量断奏间隙。
- 记号错误默认中止，加 `--lenient` 才强行继续；小节拍数不符默认打印警告（加 `--strict` 则中止）。转换时音符仍按解析顺序依次排列。
- `to-midi` 不会自动创建不存在的输出父目录，请使用已存在的目录或当前目录下的文件名。
- `to-midi` 不写入显式 MIDI 拍号元事件（读回文件时默认呈 4/4，见“已知限制”）。

### MIDI 转简谱（`to-jianpu`）

```bash
python jianpu_midi.py to-jianpu input.mid output.txt
python jianpu_midi.py to-jianpu input.mid output.txt --key G --track 0
python jianpu_midi.py to-jianpu input.mid          # 不指定输出路径时直接打印到终端
python jianpu_midi.py to-jianpu input.mid out.txt --format d2 --mode minor
```

- 参数：`--track`（在含音符的非鼓乐器轨中的 0 起始序号，默认 `0`）、`--key`（默认 `C`）、`--format d1|d2`（默认 `d1`）、`--mode`。
- 速度优先取 MIDI 里的第一个速度事件；没有时调用速度估计（估计值大于 160 BPM 时反复折半）。
- 音符端点对齐到 0.5 拍网格；当任一端点落在 0.25 拍奇数倍附近时改用 0.25 拍（十六分音符）网格。小于网格的时值会被抬到网格长度，短于网格的空隙会被并掉。
- 跨小节的音符在小节线处切开，在下一小节重新起记，使每一输出行恰好一小节。和弦与重叠音会被压成单旋律线（见“已知限制”）。
- `d1` 输出中，从整拍开始的相邻两个 0.5 拍音符会合并成 `a_b` 对；长时值拆成 `·`、`-`、`/`、`//` 组合。`d2` 直接输出 `音高(拍数)` 显式拍数。
- 输出文本文件为 UTF-8 编码、LF 行尾。

### 短种子旋律（`to-seed`）

```bash
python jianpu_midi.py to-seed score.txt seed.mid --bars 2 --velocity 80
```

从开头依次累加完整事件（含休止符），直到累计拍数达到 `bars * beats_per_bar`（默认 `--bars 2`），写出短 `.mid`（乐器名 `SeedMelody`、`program=0`，同样采用 95% 时值截短）。会自动创建输出文件的父目录。可用于给旋律生成模型准备短种子乐句或做动机草图。

### 谱面体检（`check`）

```bash
python jianpu_midi.py check score.txt
```

打印头部状态（主音 MIDI 数值、调式、拍号、BPM）、小节数、主旋音数与密度、音域、相对主音的音级，以及记号错误与小节拍数不符明细。

退出码：`0` = 无错误；`1` = 仅有错拍小节；`2` = 存在记号错误。

### 音频转 MIDI（`wav2midi.py`）

```bash
python wav2midi.py input.wav output.mid
python wav2midi.py input.wav output.mid --fmin A2 --fmax C6 --velocity 64 --program 0
```

参数：`--sr`（重采样率，默认 `22050`）、`--fmin`（最低基频音名，默认 `A2`，约 110 Hz）、`--fmax`（最高基频音名，默认 `C6`，约 1046.5 Hz）、`--velocity`（默认 `80`）、`--program`（GM 乐器号，默认 `0` 钢琴）。输入与输出路径都是必填位置参数。输入文件不存在时退出码为 `1`；输出父目录会自动创建。

## Python API 示例

### 文本解析与渲染（无需 `pretty_midi`）

```python
import jianpu_midi as jm

text = "1 = C 4/4 ♩ = 90\n| 1 3_5 2· 0/ |\n"
res = jm.parse_bars(text)
print(res["state"])    # {'tonic': 60, 'beats_per_bar': 4, 'bpm': 90, 'mode': 'major'}
print(res["events"])   # [(60, 1.0), (64, 0.5), (67, 0.5), (62, 1.5), (None, 0.5)]
# res 还包含 'bars'、'errors'、'barerrs'

events, state = jm.jianpu_to_events(text, mode="major")  # -> ([(pitch|None, beats)], state)

notes = [(0.0, 1.0, 60), (1.0, 0.5, 62), (1.5, 0.5, 64)]
lines = jm.render_jianpu(notes, state, fmt="d1")          # -> ["| ... |", ...] 字符串列表
```

`pretty_midi` 只在 MIDI 子命令处理函数（`_load_pm`、`cmd_to_midi`、`cmd_to_seed`）内部按需导入，因此未安装 `pretty_midi` 也能做纯文本解析与渲染。

### 单旋律音频转写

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
# 键包括：'duration_sec', 'voiced_frames', 'voiced_ratio', 'onsets',
#         'notes_added', 'skipped', 'pitch_min_midi', 'pitch_max_midi', 'out_file'
```

`input_wav` 和 `output_mid` 既接受 `str` 也接受 `pathlib.Path`。

## 音频转 MIDI 原理与限制

`wav2midi.py` 是基于基频跟踪的单旋律转写器，不是通用的多乐器扒谱模型：

1. **仅限单旋律。** `librosa.pyin` 每帧最多估计一个基频。多声部/和弦、多条旋律线、鼓和厚重伴奏都会干扰基频估计。脚本不做声源分离，只输出一条单乐器轨，音符按时间顺序互不重叠。
2. **起音决定音符边界。** 音符起点来自默认参数的 `librosa.onset.onset_detect`（`hop_length=256`，在 22050 Hz 下每帧约 11.6 毫秒）。伪起音会把一个长音拆成多个同音高音符，漏检起音则会合并音符。对干净独奏或合成信号，给每个音加清晰的包络或短间隔有助于稳定起音检测（仓库测试采用 30ms 淡入淡出加 80ms 静音间隔）。
3. **只取起音帧的基频。** 每个起音时刻 `t` 的音高取自 `pyin` 在 `round(t * sr / 256)` 这一帧的估计值，而不是整段音符的中位数。边界过渡帧或起音帧可能给出不准的音高或 `NaN`。若该帧为 `NaN` 或四舍五入后 MIDI 音高不在 `21..108` 范围内，该起音会被跳过（计入 `stats` 的 `skipped`）。所有音高对齐到十二平均律整数 MIDI 音，不写弯音（pitch bend）。
4. **音符结束时间。** 每个音符的 `end` 取下一个起音时间；最后一个音符的 `end` 固定为它自己的 `start + 1.0` 秒，可能超出音频总时长。
5. **固定力度与平均律。** 所有音符使用固定 `--velocity` 和 `--program`。强弱变化、弹性速度（rubato）、装饰音与微分音等表现不建模。
6. **输入格式。** 通过 `librosa.load(..., sr=sr, mono=True)` 读成单声道并重采样到 `--sr`。具体支持哪些格式取决于 `librosa` 的音频后端（PCM WAV 通用，压缩格式取决于后端解码器）。

## 简谱与 MIDI 转换的已知限制

- **单旋律事件流。** 解析结果是一条 `(pitch|None, beats)` 序列。`to-jianpu` 每次只转一条乐器轨（`--track` 选择）；轨内同时或重叠的音符会被压成单旋律线。
- **`--key` 只取首字母。** `to-jianpu` 通过 `TONIC[key[0].upper()]`（`C`=60 … `B`=71）计算主音。传 `--key F#` 或 `--key Bb` 时，音高计算仍按 `F` 或 `B`，不会把 `#`/`b` 计入主音半音偏移，但头部文字会原样打印传入字符串。建议 `--key` 只传自然音字母（`C D E F G A B`），升降调号在简谱文本里用 `1 = F#` 表达。
- **拍号按整数四分音符拍建模。** `beats_per_bar = 分子 * (4 // 分母)`。分母为 8 的复拍子（如 `6/8`）会算出 `4 // 8 = 0` 拍，无法正常工作。请使用以四分音符为拍的拍号（`4/4`、`3/4`、`2/4` 等）。
- **MIDI 里的拍号与调号元信息。** `to-midi` 只写速度和音符，不写显式拍号、调号元事件；调号只体现在音高上。`to-jianpu` 用 `--key`（默认 `C`）定主音，拍号取 MIDI 第一个拍号（无则 4/4），因此非 4/4 作品若想无损读回拍号，需确保 MIDI 内带有拍号信息或自行指定。
- **网格量化会丢失三连音时值（MIDI→简谱方向）。** `to-midi` 能把 `7_7_6` 按精确的 1/3 拍写进 MIDI，但 `to-jianpu` 会把端点吸附到 0.25 或 0.5 拍网格，不会还原三连音记号。
- **跨小节长音回读后变成两个音。** `to-jianpu` 把跨小节长音切开并在下小节重新起记，回读时会解析成两个独立起音的音符（没有跨小节连线合并）。同理，`to-midi` 会把小节内的 `-` 并入前一个事件，但小节开头的 `-` 没有可延长的前置事件，也不会给 MIDI 增加休止时长。
- **音名拼写规则固定。** 大调模式把黑键拼成升号（`#1`、`#2`、`#4`、`#5`、`#6`）；小调模式用固定表映射相对主音的音高（`0->1, 1->#1, 2->2, 3->3, 4->#3, 5->4, 6->#4, 7->5, 8->6, 9->#6, 10->7, 11->#7`）。不区分和声/旋律小调、等音异名偏好，也不建模连线/圆滑线/延音 ties 记号。

## 运行测试

先装好测试所需的全部依赖（测试包含真实音频转写，且不做任何跳过）：

```bash
pip install -r requirements-audio.txt
python -m unittest discover -s tests -v
```

预期输出末尾为 `Ran 36 tests ...` 和 `OK`，跳过数为 0（MIDI 文件往返与两个 `wav2midi` 音频测试均真实执行）。

也可以运行轻量独立自检脚本（45 项检查，不依赖 `pretty_midi`，不写盘）：

```bash
python jianpu_selftest.py
```

全部通过时打印 `通过 45 / 45` 并以退出码 `0` 结束（失败为 `1`）。

测试产生的所有临时文件（`.txt`、`.wav`、`.mid`）都放在系统临时目录的 `tempfile.TemporaryDirectory()` 中，测试结束后自动清理。

### CI workflow 文件位置说明

`ci/test.yml` 是一份 GitHub Actions workflow 定义，特意放在 `ci/` 目录下，避免推送本仓库时需要令牌具备 GitHub `workflow` OAuth 权限范围。如需让 GitHub Actions 实际运行它，请在你自己的仓库里用有 workflow 权限的账号/令牌把 `ci/test.yml` 移动或复制到 `.github/workflows/test.yml`。该 workflow 会安装 `requirements.txt` 与 `requirements-audio.txt`，执行 `python -m unittest discover -s tests -v` 和 `python jianpu_selftest.py`。

## 许可证

MIT License — Copyright (c) 2027 kimfirefly。详见 `LICENSE`。
