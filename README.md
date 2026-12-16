# 映序 · Cineweave

**AI-native video editing skill + local Python CLI** · [下载技能](https://github.com/MiraPhase/cineweave/releases/latest/download/cineweave.zip) · [English quick start](#english)

四个字慢慢靠拢。第 20 帧附近，轻轻响一下，英文从纸上露出来。用这个三秒的小片头，就能试出你这台机器能否排中文字、合成声音、导出 MP4，再把文件逐帧读回来。

![合成片头《一秒的光》，第 3、20、36 帧，帧号从零开始](assets/examples/first-strip.jpg)

图取自[示例时间线](assets/examples/first.json)的本地实际导出。没有外部视频或音乐，换台机器字形可能不同。

映序把 AI 的剪辑决定写进能改的 JSON。你可以让代理选镜头、排节奏、解释每一剪，也可以在终端直接改时间线并复渲。成片和项目归你保管。

## 跑通第一条片子

准备 **Python 3.11+**、能在终端运行的 **FFmpeg 与 ffprobe**（需要 libx264 和 AAC 编码器），以及可用的中英文字体。例如 Windows 宋体或 Linux 的 Noto CJK 和 DejaVu。下载仓库解压，在能看到 `SKILL.md` 的文件夹打开终端。下列命令会在旁边新建一个 `first-cut` 工作目录，请先确认该名字空闲。

**Windows · PowerShell**

```powershell
$skill = (Get-Location).Path
$w = "$skill/scripts/weave.py"
$project = New-Item -ItemType Directory ../first-cut -ErrorAction Stop
Set-Location -LiteralPath $project.FullName
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r "$skill/scripts/requirements.txt"
& $py $w doctor
```

确认 `issues` 为空，`chinese_font` 和 `latin_font` 都能找到字体，再在同一个窗口运行。

```powershell
Copy-Item "$skill/assets/examples/first.json" cut.json
& $py $w check cut.json
& $py $w render cut.json -o first.mp4
& $py $w qc first.mp4 --edit cut.json -o verify
```

**macOS / Linux**

```sh
skill="$PWD"
w="$skill/scripts/weave.py"
mkdir ../first-cut && cd ../first-cut || exit 1
python3 -m venv .venv
py=.venv/bin/python
"$py" -m pip install -r "$skill/scripts/requirements.txt"
"$py" "$w" doctor
# Check issues and both fonts before continuing.
cp "$skill/assets/examples/first.json" cut.json
"$py" "$w" check cut.json
"$py" "$w" render cut.json -o first.mp4
"$py" "$w" qc first.mp4 --edit cut.json -o verify
```

打开 **first.mp4**，再看 **verify/qc.json**。这份样例应有 72 帧，960 × 540，24 fps，3 秒，双声道 AAC。报告里的 `still` 提醒你回看停顿，低变化的纸面可能触发它。本次 Windows 试跑解码了全部 72 帧，警告为空。自动检查无法判断字是否好读、声音是否舒服。

试试把 `cut.json` 的“一秒的光”换成“猫在等风”，用 `-o cat.mp4` 再渲一次。想让字慢一点聚拢？看[两版对照练习](references/film-study.md)。

## 给 AI 用

将含 `SKILL.md`、`scripts`、`assets`、`references` 和 `agents` 的整个仓库放到技能目录，例如 `~/.agents/skills/cineweave/`，避免多嵌套一层。已有同名技能先备份。重启支持该目录的代理，打开刚才的 `first-cut`，发给它这句话。

> 用 $cineweave，使用当前目录 .venv 中的 Python。复制 cut.json，只把主标题改成“猫在等风”，保留音效时间。导出 cat-v2.mp4，复查首尾帧与音画长度。不要联网或覆盖原文件。

只用命令行可跳过技能安装。卸载时移走技能文件夹并重启代理。虚拟环境可以单独移除，先保留自己的工程、素材和成片。

## 下一剪

| 想做的事 | 从这里开始 | 要自己确认 |
| --- | --- | --- |
| 参考一个片子的快慢 | [拆片、选段、起剪](references/cli.md) | 闪光可能被当成切点，速度变化也可能来自主体 |
| 每个位置都有备选镜头 | [选镜与叙事](references/direction.md) · [试剪对照](references/gestures.md) | 排名依据画面特征，语义和因果要靠人判断 |
| 改字幕、混音或做片头 | [时间线](references/timeline.md) · [动效配方](references/plates.md) | 检查字体、末帧与对白。玻璃游标另需 ModernGL ≥ 5.10 和桌面 OpenGL 3.3 |

- Python 依赖见 [requirements.txt](scripts/requirements.txt)。不要在同一环境混装多个 OpenCV 包。内存紧张时逐个渲染，试片加 `--short-side 360`。设置环境变量 `CINEWEAVE_SINGLE_THREAD=1` 可将脚本显式配置的编解码与 OpenCV 工作线程限制为 1。
- 样例在装好依赖后可离线运行。`discover` 和 `collect` 会访问外网。仅处理有权使用的来源，先核对项目里的路径和链接。`pack` 会复制完整原素材，回看页可能含画面、备注和文件名，分享前逐项检查。
- 反馈请在 Issues 附上系统、复现命令、期望和实际表现，尽量用上述合成工程。先隐去个人路径、凭据和素材。开发自测在仓库根目录运行 `python -X utf8 -B -m unittest discover -s scripts/tests -v`，使用装好依赖的解释器。

## English

Cineweave lets an agent propose edits in JSON. The local CLI can also run without an agent or model key. Install Python 3.11+, FFmpeg with libx264 and AAC, ffprobe, Latin and CJK fonts. Run the commands above from the repository root in order. Check both font entries in `doctor`. Play `first.mp4` and look for 72 decoded frames and three seconds of stereo audio in `verify/qc.json`. Edit the first title in `cut.json` and render to a fresh filename. The preview shows frames 3, 20 and 36 from a synthetic Windows render. Other platforms were not tested here.

For agent use, copy the full folder to a supported skill location such as `~/.agents/skills/cineweave`, restart and invoke `$cineweave`. Point it to the virtual environment in your project. Move the skill out and restart to uninstall. The example works offline after setup. Web collection uses the network. Review rights and privacy before sharing full source bundles or review pages. Report issues with sanitized commands and synthetic inputs.

[MiraPhase · MIT](LICENSE) 适用于仓库原创内容。外部软件、字体和你的素材各自遵循原许可。
