# 从输入到 MP4

从任意新工作目录运行。所有路径相对当前命令，JSON 内引用相对该 JSON 文件。输出用新文件名或空目录。所有命令可加 `-h`。下文的 `$w` 是入口脚本绝对路径，`$py` 是解释器。

## 环境与独立试片

```powershell
$w = Join-Path $HOME '.agents/skills/cineweave/scripts/weave.py'
$py = 'python'
& $py $w doctor
$examples = Join-Path (Split-Path (Split-Path $w)) 'assets/examples'
& $py $w build (Join-Path $examples 'float.json') -o title-test
& $py $w reel --opener ink --height 360 --brand 流光 Lightform --reply 让时间慢下来 -o tryout
```

手工解压使用时把 `$w` 换为解压目录中的脚本。macOS 和 Linux 用 `python3 /path/to/cineweave/scripts/weave.py` 替代 `& $py $w`。需要 Python 3.11+、FFmpeg 和 ffprobe，FFmpeg 需支持 libx264 与 AAC。缺少 Python 依赖时用工作目录中的虚拟环境安装 `python -m pip install -r "<Skill目录>/scripts/requirements.txt"`。有兼容 OpenCV 时不要叠装另一套。中文需要本机有宋体、微软雅黑、苹方或 Noto CJK 等字体。只有玻璃游标依赖 `moderngl` 与桌面 OpenGL 3.3，`doctor` 报告包可见性，实际创建图形上下文以渲染为准。无图形环境可显式选 `--opener ink`。

`build` 从内置示例生成 5 秒有声片头 `title-test/film.mp4`、工程和动效配方，换字只需改一处，详见 [动效配方](plates.md)。上面的 `reel` 在没有外部素材时从数学曲线生成 10 段视频，输出 `tryout/spot.mp4`、`edit.json`、`score.wav`、动效配方和质检。全程本地。需要简短冒烟测试时无需渲染完整发布片，直接 `render` 包内的 [三秒时间线](../assets/examples/first.json)。

## 路径一 · 拆参考，保留自己的素材

```powershell
& $py $w analyze reference.mp4 -o study --sample-fps 30 --max-seconds 37
& $py $w catalog ./media -o bin
& $py $w selects bin/catalog.json -o pool --sample-fps 12 --min-sec 0.45 --window 7 --size 1920x840
& $py $w match pool/selects.json --after v01-002 --by shape -o pair
& $py $w plan --profile study/profile.json --catalog pool/selects.json --pick 'v01-002,v02-001,v01-005' --look archive --seconds 7 --size 1920x840 --fps 24 --title 明年花开 -o cut.json
```

`37` 仅示范如何裁去一条参考的尾部，按实际内容改。所有 ID 按输出替换。只想一次起剪可在 `plan` 中用 `--reference reference.mp4` 代替 `--profile`，会另建同名 `.study` 目录。

- `analyze` 默认取前 300 秒，按 PTS 采样，采样率封顶 60。输出 `profile.json` 和抽样至多 32 格的 `contact.jpg`。`shots` 每段有起止秒、平均颜色、对比度、边缘重心与特征运动。`cut_score` 是变化强度，不能按概率解读。`motion.confidence` 表示跟踪支持度，低可信度时回看主体。水平正向为画面特征向右，竖直正向向下。`pace.windows` 给每 10 秒变化密度。`onsets` 为起音候选，`beats` 仅在节奏规则时返回网格。鼓点缺席、倍速歧义和环境声很常见。
- 默认按峰谷和目标时长重排切点，近邻候选与音乐起音可获优先。`notes.matched` 记录迁移关系。可复制报告修订 `shots`，从 0 连续到 `duration`，联动修正 `start/end/duration`。`--lock-cuts` 要求输入镜头数含可选尾卡与参考段数相等，按 `round(源切点秒 / 源分析秒 × 目标总帧)` 锁定。取整冲突时提高帧率、延长时长或合并非必要切点。它不校正误检，不自动复制内容、调色或相机轨迹。反复用同一视频的不同入点请通过 `selects` 或清单。散文件重复路径会去重。
- `catalog` 扫指定目录一层，给自然排序、指纹、规格和首中尾样图。动画图片先转视频。`selects` 默认每条最多分析 300 秒，`--seconds` 最大 3600，过短剔除、长段分窗，保留剪辑余量。看 `index*.jpg`，再按 `in` 与 `available` 回看片段。默认 `use=false`，传 `--pick` 按列出的 ID 顺序选用，或复制清单并手选 `use=true`。`match` 用首尾亮度结构、边缘、色彩和运动提示顺接，`--by shape|color|motion|contrast`，不能自动判题意。`--size` 改的是匹配用的中心裁幅。
- 手工输入条目可携带 `role/note/rights/origin/in/source_out/speed/focus/pose/keys/ease/layout/grade/move/angle/caption/text/source_db/entry`。不要把参考片、下载缓存、样图或试片丢入原素材目录。已知参考指纹会被 `plan` 拒用作素材、配乐或旁白。转码后指纹会改变，仍需自己分开。

## 硬切很少，画面一直在动

```powershell
& $py $w flow reference.mp4 --sample-fps 12 -o motion
& $py $w trace reference.mp4 --flow motion/motion.json --link-video -o motion.html
& $py $w guide motion/motion.json --marks '1,3.start,5' -o gesture.json
```

按实际编号替换。用 `trace` 看改变前、峰值和改变后的画面，选择后“导出节奏”即可复制 JSON。命令行的 `guide` 是另一种选法。可把手选的时间表交给 `plan --profile`，报告时标清 `basis=reviewed_visual_events`。回看页面会嵌入原片静帧，按素材使用范围保存。参见 [连续运镜与试剪对照](gestures.md)。

## 路径二 · 自主找片、按音乐起剪

```powershell
& $py $w discover $sourcePage -o leads.json
& $py $w collect choices.json -o found --budget-mb 300
& $py $w selects found/catalog.json -o takes --seconds 120 --size 1080x1920
& $py $w pulse score.wav -o beats.json --seconds 16
& $py $w plan --catalog takes/selects.json --pick 'v01-001,v02-001,v03-001,v04-001' --look sport --music score.wav --beats beats.json --seconds 12 --size 1080x1920 --fps 25 -o cut.json
```

先将 `$sourcePage` 设为允许采集的公开 HTTPS 素材页。按 [导演手册](direction.md) 做网站检索和来源核实。`discover` 解析指定 HTTPS 公开网页上的候选直链，也可接受直链，不运行网页脚本，不全网爬取。将 `leads.json` 另存为 `choices.json`，在有依据的条目填 `use=true`、`rights`、`role`、`note`。`collect` 只按清单获取，失败、重复及已用字节写入 `catalog.json`，部分成功时也查 `failed`。预算为本次全部下载的 MiB，文件上限 128 项。无明示许可的演示素材只能依用户已有权利和具体用途处理。公开链接不代表自由商用。不要导出浏览器 Cookie、绕权限或将网址签名写入项目。没有直链时换来源或请用户提供原文件。

已有素材时省去网页步骤。`plan ./media --look memoir --seconds 15 -o cut.json` 可以直接起稿。`--voice` 可附旁白，`--silent` 关闭混音。无 `--music` 时按风格生成原声，指定音乐时测量其节奏，也可用自己的 `--beats` 秒数数组。含对白时优先听感和语义。自动输出需细剪，见 [工程格式](timeline.md)。

## 三组候选，哪一组能接起来

`match` 回答单个切点的问题。几个位置都能换片时，让 `audition` 按整段比较。先看 `selects` 联系表，为每个叙事位置列 1–24 个候选 ID。这个选择等同于 `--pick`，即使清单的 `use` 仍为 false 也会采用。只把能承担这个动作、来源已审的片段列进去。第一步找真实画面，第二步才比较衔接。下面把 `board.json` 和输出放在你的工作目录。ID 需要按实片替换。

```json
{
  "format":"cineweave.board.1","name":"一起向上","size":[1280,560],"fps":24,"look":"memoir",
  "slots":[
    {"role":"有人举起相机","frames":22,"choices":["v02-067",{"id":"v02-072","offset":0.24}]},
    {"role":"鸽子飞离草地","frames":10,"by":"motion","choices":["v02-109","v02-113"]},
    {"role":"学士帽飞入天空","frames":17,"by":"motion","choices":[
      {"id":"v02-145","grade":"silver","pose":[[1.52,0.5,0.435,0],[1.44,0.5,0.41,0]]}
    ]}
  ]
}
```

```powershell
& $py $w audition pool/selects.json --board board.json --limit 3 -o choices
& $py $w render choices/option-1.json -o check-1.mp4 --short-side 360
```

- `offset` 从候选入点再向后偏移的秒数。`speed` 是剪入倍速，`preference` 为 0–1 的编导偏好。`focus / move` 或 `pose` 以及 `grade` 按 [工程格式](timeline.md)。`by` 是从上一镜进入本镜时的偏好，可选 `shape / motion / color / contrast`。只有一个候选即指定该镜。每版不允许时间重叠的同源片段或指纹相同的照片。镜头过短时直接排除，全部不足时缩短所需帧数、另选可用源或调整速度。
- 每个位置都写帧数，或都不写。后一种在顶层写 `seconds` 或传 `--profile study/profile.json`。板内 `lock_cuts:true` 要求角色数与校过的段数相等。给了手写帧数时，profile 只微调与原片色彩和运动方向接近的候选排序，不改时长。`look` 提供缺省调色、节奏、配乐气质，先做满幅硬切。`silent:true` 可去音轨。
- 实际入点和尾帧按目标比例与取景低分辨率抽样，运动沿用源片段的特征跟踪，不能推断动作含义。`ranking.json` 记录每剪的结构、色彩和运动代价、暗边提示及过短剔除项。先按代价挑第一条，后续鼓励不同的组合。每轮最多保留 128 组局部路径，不保证全局最优。全片至多 48 个位置、180 项候选，最多导出五份时间线。
- 每个 `option-N.jpg` 是入出点预览，注意同一场景里可能还有隐藏的跳切、字幕、台标与镜头内遮挡。只看两端容易漏掉，实际渲染后再看中段。旧信号的暗边也可能是夜景，不自动裁切。保留署名和使用边界。只留下叙事最准确的一版，按需要加转场、对白、字幕和动效，再验一次。

### 把候选放在同一处回看

```powershell
& $py $w compare choices --render-missing --slot 2 -o choose.html
```

`--render-missing` 依次渲染缺失的编号版本，已有 MP4 读取配套质检。对照页可在同一镜头附近连续播放各版、查入点、切回整段。要让文字变成真实镜头，先锁住其他位置，只改变一个位置，确认有三份可用试剪，再用 `window`。完整试验、顺序和时长约束见 [连续运镜与试剪对照](gestures.md)。

## 固定结构产品片

```powershell
& $py $w reel --catalog takes/selects.json --pick 'v01-001,v02-001,v03-001,v04-001,v05-001,v06-001' --profile study/profile.json --brand 映序 Cineweave --cue 按 参考片 的节奏剪 --reply 让太阳慢下来 --height 1080 --opener auto -o spot
```

选 3 至 10 条，优先准备 10 条不重复的有效镜头。素材不足会重复并提示。`reel` 为 16∶9、30 fps、24 秒。2.4 秒开头、素材带与输入、6.6 至 10.6 秒十镜快剪、扇形片库和第二句、13.5 至 19 秒三镜舒展、署名与五音结尾。只有快剪段受 `--profile` 影响。无参考走原生鼓点。`--height` 支持 360、540、720、1080。`--opener needle` 强制玻璃游标，`auto` 在没有 OpenGL 时回落粒子。`--draft` 只生成编辑文件、动效和配乐。定制别的产品请用单段 `plate` 和自写时间线，避免在无真实证据时用概念动作冒充可用功能。


## 拆开这一剪

```powershell
& $py $w rhythm film.mp4 --edit cut.json -o pairs.html
& $py $w rhythm film.mp4 --edit cut.json --profile study/profile.json --link-video -o full.html
& $py $w rhythm spot/spot.mp4 --edit spot/edit.json --profile study/profile.json --span-frames 198 318 --link-video -o section.html
```

- 每一条时间线分界，两边各取一张相邻的解码帧。用方向键切换，点下排时间线定位。没有 `--profile` 时只看成片。加 `--profile` 时，以上排显示原片的候选点，按 `notes.matched` 标出成片采用的切点。只检验时间对应关系，同一段连续动作也可跨过一处分界。
- 默认整片按比例对齐。只让中间几秒跟参考时，`--span-frames` 写实际开始帧和结束帧，左含右不含，两个端点都要在镜头边界上。`reel` 的快剪段用 198 至 318。导出每页 1–240 个内部分界。长片分段看时，若参考原本对应整片，去掉 `--profile`，避免把整片参考套在截短的区间上。
- 用 `render` 导出的恒定帧率 MP4 和对应工程。若有同名 `.review/qc.json` 会核对成片指纹。仍须自己确认时间线版本。参考中的源片指纹、候选数、数据时长、映射位置和实际边界以工程记录为准。挪了时间线就同步更新 `notes.matched`。偏差超过半帧会提醒。
- 页面内嵌了成片的缩略图和镜头说明，不放参考画面。加 `--link-video` 会额外写入指向同一磁盘上成片的相对路径，允许原速、半速与重播。搬家时保留相对位置。对外传递前确认截图和备注可分享。

## 复核、成片、迁移

```powershell
& $py $w check cut.json
& $py $w render cut.json -o proxy.mp4 --short-side 360 --crf 22
& $py $w render cut.json -o film.mp4 --crf 17
& $py $w qc film.mp4 --edit cut.json -o final-check
& $py $w pack cut.json -o local-copy
& $py $w check local-copy/project.json
```

`render` 生成 H.264、BT.709、YUV420P，启用声音时为立体声 AAC 48 kHz。`--short-side` 只缩小。`--replace` 只用于自己的旧导出，读 `qc.json` 中本轮 `sheets/edge_sheets`。`check` 核对项目字段、照片与视频可读性、音轨文件和指纹，音频解码以实际渲染为准。`qc` 逐帧解码现有文件，带 `--edit` 时核对帧数、帧率和声音存在性并抽看首尾帧，也允许用同时间线的小样。`review_ranges` 是待看的暗场和静止候选。自动检测无法证明没有裁脸、乱码或字幕残留。`cuts.csv` 采用右端不含的帧号。`sources.json` 提供本地文件名、来源和指纹。`pack` 按文件原样收齐音画，含未使用但仍在 assets 中的条目，先删多余条目。带 `font_file` 先处理字体许可并另存去掉该字段的迁移本。给动效资产显式填写 `recipe` 时，`pack` 也会把配方和其中的媒体重链接到工程。没有写出的关联不自动猜测。自行写的 Python、字体和单独的音轨生成程序需另带。

```powershell
& $py $w build title-test/project.json -o title-v2
& $py $w pack title-v2/project.json -o local-title
```

`build` 按依赖顺序重新计算有 `recipe` 的资产，显式指定的普通音视频仍检查指纹。可用 `--draft` 只出工程和动效。要复现已有编码，在 build 和 render 上明确给相同的 --crf（12–32，默认 18）。reel 在 720p 及以上用 16，较低分辨率用 20。输出必须是新目录。配方互相引用造成环路会拒绝。`pack` 保留已渲染版本，`build` 采用现有配方重渲，后者在换字体、换显卡、换环境时可能有差别。检查工程来源和可用磁盘空间，用自己确认过的 JSON，必要时先移除不需要的路径。
