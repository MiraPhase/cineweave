# 可编辑工程 cineweave.1

`plan` 产生的 JSON 就是工程，可手写。字段名和类型会检查。时间线从零开始连续拼接，镜头的 `frames` 求和除以帧率即总时长，转场不会减少这个总长。下面的例子需要准备一段可用视频和一张照片。

```json
{
  "format":"cineweave.1","name":"在风里","size":[1920,840],"fps":24,
  "bg":"#e8e3d7","fg":"#1b2c39","grain":0.85,"vignette":0.09,"seed":408,
  "assets":{
    "steps":{"file":"media/steps.mp4","origin":"自摄","rights":"本人拍摄"},
    "print":{"file":"media/print.jpg","origin":"相册","rights":"已确认本片使用范围"}
  },
  "shots":[
    {"asset":"steps","in":2.3,"speed":1,"frames":42,"grade":"warm","fade_in":4,
     "keys":[[0,1.07,0.51,0.5,0],[27,1.15,0.56,0.5,0],[41,1.09,0.59,0.51,0]],
     "ease":"smooth","note":"追到手离开画面的瞬间"},
    {"asset":"print","frames":34,"layout":"print","caption":"APR   08","angle":-3,"move":"push",
     "entry":{"type":"dissolve","frames":5}},
    {"frames":56,"paper":true,"text":[{"value":"在风里","at":[0.5,0.47],"size":0.15,
     "font":"serif","anim":"track","anim_frames":11,"spacing":0.018}]}
  ],
  "audio":{"mood":"paper","target_lufs":-16,"events":[{"time":1.63,"kind":"page","gain":0.7}]},
  "notes":{"mode":"director"}
}
```

要给 `rhythm` 做对照，`notes` 中记录 `reference_duration`（秒）、`reference_cuts`（不含零点与结束）、`reference_sha256`（参考原片指纹）和 `matched`。后者是按时间排好的列表，每项含从零开始的 `frame` 与原片的 `reference_s`。换算后取最近整帧。`plan`、`reel`、`audition` 在采用参考时会自动填写相关信息。手工换序后要重对这些数字。

## 全片与文件

- `size` 为宽高两个偶数，单边 96–4096，总像素不超过 4096×2160。`fps` 为 12–60 的整数。按 0.05–180 秒一卷制作，超长片分段检查。相同镜头反复使用引用同一个 ID。常规 `assets` 中 `file` 必填，`origin / rights / note / sha256` 可选。写入指纹后换文件会报错，先复核身份和入点，再更新指纹。
- 构建模式允许把某一项写成 `{"recipe":"thread.json","origin":"本地原创动效"}`，先用 `build` 生成带 `file`、`sha256` 和 `recipe_sha256` 的工程，然后可以 `check / render / pack`。已渲染的动效若需保留可编辑性，提供 `file` 和 `recipe` 两项。配方的 `tiles / mask / head / photo` 也会收集。多个配方间若依赖同一动效，填写一致的源路径，例如片头项使用 `file:"intro.mp4"`，下段配方用自己的相对路径引用这同一个文件。
- 色号均为 `#RRGGBB`。`grain` 为细颗粒标准差 0–20，`vignette` 为边缘压光 0–1。片头不要一律用同一套滤镜。`font_file` 是本机已有许可的 TTF、TTC 或 OTF，全片优先。`notes` 自由记录设计和核验，`notes.warnings` 会进入质检，改完旧警告记得同步更新。
- `check` 前排除 HDR 片源，先用合适的色彩管理工具另做 SDR 工作副本。输出支持本机 FFmpeg 能解码的常规视频和 Pillow 可读的静态照片。`in` 是文件内相对秒，调速不会改变这个起点。

## 镜头与相机

| 字段 | 语义和约束 |
|---|---|
| `asset / frames` | 省略 asset 为纯色或 `paper:true` 纸面。每镜至少 1 帧 |
| `in / speed` | 仅视频，倍速 0.125–48。需准备约 `(本镜帧 + 下镜转场帧) × speed / fps` 秒连续素材。慢速是复帧重采样，优先取高帧率源 |
| `source_out` | 视频里最晚可用的原文件秒数，右端不含。由选段清单的入点与可用时长推算。先剪断源再变速，防止叠化带进下一镜或原声。手工转场所需余量不足时末帧停住并报警，自动安排转场会优先硬切 |
| `tail` | 默认源短报错，只有有意定格才用 `"freeze"`。前镜转场余量不足会提示停帧 |
| `layout` | `full` 满幅、`fit` 完整放入、`matte` 留边、`window` 圆角、`print` 相纸、`cyan` 蓝晒、`film` 胶片、`circle` 圆窗、`spread` 单侧排版、`split` 同源三处取景、`stack` 三张叠贴、`scan` 双色扫描、`screenprint` 网印。多来源分屏用 `grid` |
| `caption / angle` | `print` 和 `cyan` 的短标注、相纸旋转度数 |
| `move / focus` | 基础运动选 `hold / push / pull / punch / dolly / left / right / up / down / float`。focus 为归一化取景中心，原点左上，y 向下 |
| `pose` | 起止两个 `[放大倍数,x,y,角度]`。除 `fit` 可下至 0.05 外倍数为 1–20，正角逆时针。满幅会夹紧中心避免露黑。想平移需留放大余量 |
| `keys` | 多个 `[本镜帧序号,放大倍数,x,y,角度]`。首帧为 0，末帧为 `frames-1`，严格递增。`keys` 与 `pose` 二选一，有其一时优先于 `move` |
| `ease` | `linear / smooth / cubic / in / out / brake / step`。关键帧逐段缓动，连续跟拍从 linear 起试 |
| `grade / shade` | `clean / raw / warm / silver / night / punch / cyan / mono / print`。`shade` 在文字之前压暗画面 0–1 |
| `entry` | 默认硬切。对象 `{"type":"whip","frames":5}` 也支持 `dissolve / dip / slide / zoom / light / iris / reveal`。从本镜开头向后计算，前镜会继续解码。首镜使用 fade_in |
| `fade_in / fade_out / fade_color` | 画面连同字一起淡入淡出的帧数和颜色，默认黑。`note` 写下镜头作用和取景证据 |

`text` 为图层数组。`value` 支持换行，`at` 的 y 是字框中线，`anchor` 可选 `left / center / right`。`size / spacing / stroke` 按短边归一，`max_width` 按全宽。`font` 可选 `serif / sans / bold / heavy / book / brush / mono / narrow / italic`，实际字形随系统回落。`anim` 为 `none / rise / track / wipe / fade / snap / type`，`start` 含起始帧，`end` 不含指定帧，`anim_frames / fade_out` 为帧数。`color / shadow / opacity` 控制前景。复杂背景明确写颜色和阴影。中英文混排和标点要看渲染帧，文字别挡主体。

## 混音

`audio:null` 不输出音轨。其余使用 48 kHz 双声道。`mood` 为 `paper / glass / rush / memory` 或只用外部声音和音效的 `foley`。可写 `seed`、`bpm` 40–220、`target_lufs` −28 至 −12、`bed_db`、`master_db`。目标响度是一次静态补偿并限制瞬时峰值，读回导出值。单次混合有很高的瞬态时优先降响音量。

```json
{
  "mood":"foley","target_lufs":-16,"duck_db":-8,
  "music":{"file":"music.wav","in":12.6,"db":-4,"fade_out":0.9,"rights":"本次委托配乐"},
  "voice":{"file":"voice.wav","start":1.1,"db":1,"fade_in":0.03,"fade_out":0.08},
  "tracks":[{"file":"room.wav","in":3,"start":0,"duration":3.4,"db":-11}],
  "events":[{"kind":"click","time":0.31,"gain":0.7,"pan":-0.2}]
}
```

`music / voice / tracks[]` 统一以秒填写，`start` 在全片，`in` 在源内，`duration` 不超过剩余片长。`voice` 有声时自动压低已铺的声音，`duck_db` 不大于 0。`tracks` 是普通叠加。镜头原声默认关闭，需要时在对应视频镜头写 `source_db:-8` 且保留 audio。变速原声用 atempo，重要对白最好单独提供正常速度音轨。`events` 可选 `click / page / bell / whoosh / shutter / hit`，`gain` 0–2，`pan` −1 至 1，`time` 为全片秒。风声等有准备段，峰值需提前试听。
