# 动效配方

动效是一段可以独立渲染、换入主时间线的无声视频。把它当作镜头，留出前后动作余量，声音集中在主工程中处理。

```powershell
& $py $w plate ink.json -o ink.mp4
& $py $w plate reveal.json -o reveal.mp4
```

通用开头为 `{"format":"cineweave.plate.1","kind":"ink","size":[1280,720],"fps":30,"frames":84}`。补齐对应字段后保存。2 帧起，最长 30 秒，宽高规则同 [工程](timeline.md)。路径相对配方。`text` 叠字与时间线一致，`grain / vignette / seed` 可选。颜色为六位十六进制。看 `*.review/frames*.jpg`、`sources.json` 与 `qc.json`。把成品作为普通素材引用，手工替换时换新文件名并更新指纹。也可在 assets 中显式链接 `recipe`，用 `build` 自动处理依赖、重建和换版。下列示例可在本地制作。

## 从笔触到标题 · ink

[可直接渲染的流动墨迹](../assets/examples/ink.json) 以 `target` 中的静态排字为落点。也可用 `"mask":"mark.png","coverage":0.65,"at":[0.5,0.5]` 替换 target，白底黑图或有透明度的剪影，落点需完整留在画幅里。`coverage` 为最大宽、高占比。`pattern` 为 `vortex / ribbon`，`direction` 为 `gather / scatter`，`settle` 决定用于运动的时长比例 0.1–1，`swirl` −4 至 4，`count` 400–250000。`paper:false` 关闭纸纹。标题散成纸屑时，下一镜最好接有相同方向的真实动作。

## 同一刻的几种生活 · grid

```json
{
  "format":"cineweave.plate.1","kind":"grid","size":[1280,720],"fps":24,"frames":48,
  "grid":[2,2],"gap":6,"reveal_frames":4,"zoom":"in","zoom_frames":14,"featured":2,
  "tiles":[
    {"file":"dawn.mp4","in":0.8,"speed":1},
    {"file":"train.jpg","move":"push","start":3},
    {"file":"hand.mp4","in":4,"focus":[0.6,0.5],"start":5},
    {"file":"room.jpg","pose":[[1.12,0.44,0.5,0],[1.04,0.5,0.5,0]],"start":7}
  ]
}
```

`grid` 为列数、行数，各 1–6，最多 24 格。按行填满。`start` 为各格在动效内出现的帧号，`in` 为源内秒。`gap` 以像素计。`zoom` 用 `none / in / out`，`featured` 从 0 计。这里选左下角手部。小格放大有分辨率损失，动作吻合时切回全分辨率原片。逐格解码，临时空间约为宽 × 高 × 3 × 帧数个字节，超过 3.5 GB 就缩短或降分辨率。先检查每个人的脸和手势，再看整体明暗。

## 从材质到产品 · needle 与 strip

- `needle` 是一枚玻璃游标的三维镜头，使用 OpenGL 3.3 和 ModernGL。`fg` 控制玻璃色，`bg` 控制暗场。`samples` 1–4，`supersample` 1–2，`reverse:true` 反向。先小尺寸单采样，1080p 可用双采样。没有图形上下文用墨迹或实物特写替代。
- `strip` 有三种 mode。`tiles`、`head` 只取单帧，统一写成 `{"file":"take.mp4","in":1.2,"origin":"源页","rights":"本片使用范围"}`。照片省略 in。`words` 每项最多 24 字，建议更短，优先 16∶9。`fg / bg / accent` 统一字色、底色和强调色。
- `transport` 让素材在游标下穿过，再把参考放入指令。`words:["按","这段","节奏剪"]` 三段，`tiles` 3–24 项，`head` 可接上一个镜头的尾帧。`markers` 为至多 150 个 0–1 的相对位置，适合传入已确认切点。图形化音波用于示意。真实声音测量见 pulse。
- `deck` 让前一镜收进扇形卡片，再把改动写在画面上。`words:["让太阳慢下来"]` 一句，`tiles` 3–24 项，首项填前一镜尾帧，卡片只显示其中一部分。`signature` 用零或一个样本合成五笔落款，`words:["映序","Cineweave"]` 两侧各一项。直接渲染 [落款示例](../assets/examples/signature.json)。五笔是本模板的图形，正式客户品牌按其授权规范更换。
- 需要整段连起来看时，`reel` 输出的 `intro / transport / deck / signature` 四份 JSON 都可以继续改。要展示可操作软件时用真实录屏，概念片在交付说明里标出。

## 一拍落地 · poster

`impact` 和 `bounce` 各用一条短语与 `photo` 单帧，格式同 strip 的单帧。前者用印刷网点锁住动作，后者让一个点沿抛物线跑进下一镜。`focus` 取景中心，`scale` 放大 1–9，`tone` 为 `paper / accent / inverse`，`land` 为球的终点。`lockup` 用两条短语，可省照片，把点变成句号。每项 1–12 字。`at` 设字框中心，`width` 为画宽的 0.05–1.8 倍，`tilt` −24 至 24 度。注意横竖裁幅差异，检查偏转后的笔画。

```json
{"format":"cineweave.plate.1","kind":"poster","mode":"lockup","size":[540,960],"fps":25,
 "frames":54,"words":["这一拍","交给你"],"accent":"#ddfb28","at":[0.48,0.47],"width":0.8,"tilt":7}
```

## 自造抽象素材 · filament

旋转带褶皱的三维环面，以彩线采样。`variant` 取 1–10，`speed` −8 至 8，`lines` 24–1300。`fg / accent / bg` 控制主光、亮边、背景。适合用来练同素材的不同节奏。故事需要真实人或物时请按原意去找。

```json
{"format":"cineweave.plate.1","kind":"filament","size":[960,540],"fps":30,"frames":90,
 "variant":6,"lines":286,"speed":0.86}
```

### 让光丝落进笔画

[浮光的时间线](../assets/examples/float.json) 直接引用 [光丝配方](../assets/examples/thread.json)。运行 `build` 可生成五秒有声片头。光丝的 `target` 接受静态文字层。`unravel` 和 `settle` 为开始散开、完全落字的时长比例，分别默认 0.23、0.78，间隔需超过 0.08。`swirl` 控制弧线，取 −2 到 2。每条丝有 240 个固定身份的光点，它们从曲面上解开，依据出发时的空间次序配到笔画，最终亮度来自这些光点。大字号需要更多线，先看中段亮度和细横画再决定点数。

把 `float.json` 和 `thread.json` 一起复制到工作目录。修改 `thread.json` 的 `target[0].value` 可换文字。时间线和配方的画幅和帧率一起改。需要自定义节奏时同步修改帧长和钟声时机。

## 让一个词打开成镜头 · window

先运行 [试剪对照的完整范例](gestures.md)，从生成工程的 `recipes/001.json` 副本开始改。`window` 命令可同时生成影像、声音、时间线和质检。直接用 `plate` 只制作无声段落。

- `tiles` 依次写三条已渲染的横向 SDR 视频。每项有 `file / sha256 / origin / rights / note`，使用相同的画幅、帧表与播放时长。`cuts` 是每镜的起始秒数和最后的结束秒数，从 0 开始，2–9 镜，每镜至少 0.075 秒，总长 1–30 秒。`slot / lead / choice` 均从 1 开始，依次表示替换第几镜、开场第几版、选中哪版，开场与结果不同。用命令行生成时会核实三版只改变一个位置。
- `words` 六项依次为原句前半、A、B、C、落版左字和右字。文字尽量短。`bg / fg / accent` 控制底色、文字与标记色。横画幅宽高比 1.6 至 2.45，宽至多 2560，高至少 180，时长 12–30 秒。`window` 命令固定 24 秒，其余用配方自定义，需重排声音。
- `markers` 是 12 个 0–1 的相对位置。按顺序控制选词、展开、整带、靠近、备选、换第一版、回原版、选定、回放、收起、读字、落版。默认值 `[.070,.133,.196,.256,.315,.375,.443,.530,.608,.814,.860,.902]`。位置与默认偏差不可超过全长的 4.6%，各段也要给运动留出空间。详见 [timeline 函数](../scripts/cine_window.py)。保持 576 帧时，相邻最小间距含片头尾约为 `20 23 31 24 28 25 24 25 26 54 23 22 35` 帧。换时长按比例调整。相位、镜头轨迹和字号按新主体检查。
- 为控制内存，摘录逐条解码，在临时盘缓存 JPEG，单段最多约 180 张、30 fps。长镜头及高帧率输入会重采样。该动效用于可视演示，保留原版单独交付。`build` 重算影像，沿用已经收集的配乐。改变动作时刻时宜重新运行 `window` 来同步配乐，或自行另作声音。
