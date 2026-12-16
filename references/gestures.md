# 连续运镜与试剪对照

一条发布片可能在同一画面里完成几次推近、换词、展开和提交。先分辨是换了镜头、画面里的东西变了，还是整个视点在动。当观众在意一个动作怎样接上另一个动作时，保留动作前后的停顿。

## 一条镜头里有几个动作

在新目录运行，`$w` 和 `$py` 的赋值见 [运行手册](cli.md)。

```powershell
& $py $w analyze reference.mp4 -o study
& $py $w flow reference.mp4 --sample-fps 12 --min-gap 0.6 -o movement
& $py $w trace reference.mp4 --flow movement/motion.json --link-video --title 参考拆解 -o movement.html
```

1. 先看 `overview*.jpg` 的全局顺序，再看 `moves*.jpg` 每行的动作前、变化峰值、动作后。`analyze` 提供分镜线索。`flow` 同时看局部像素变化与特征点，不要求出现硬切。它可能把硬切、字幕、物体运动和镜头运动都报出来。一行图不足以判断方向时，回看原片。
2. 打开本地 `movement.html`，逐个回看。左右键移动，M 保留或移除。点击之前、动作点或之后的画面可放大。原片没变、地址可用且浏览器支持其编码时，可原速或半速回看。灰色曲线表示相邻采样图中变化显著的像素占比。视野大幅推近时曲线往往变高。一个闪烁的光标也有可能给出独立峰值。
3. “导出节奏”会生成可选中的 JSON，可直接作为文本交给映序，或在新文件 `guide.json` 中保存。也可点“保存文件”，浏览器可能限制下载。节奏文件只包含时间、编号、来源指纹等数据。**HTML 内嵌此片静帧**，`--link-video` 另加相对播放链接。分析他人的参考时，回看页和抽帧只作本地研究，交付项目优先给节奏数据。
4. 不用网页也可以手选。下例取第一处的峰值、第四处的起点和第七处的结束。按实测 ID 更换，时间必须严格递增、不含首尾。一个事件只用一次。

```powershell
& $py $w guide movement/motion.json --marks '1,4.start,7.end' -o guide.json
& $py $w plan ./four-shots --profile guide.json --lock-cuts --seconds 8 --fps 24 --size 1280x720 --look launch -o preview.json
& $py $w render preview.json -o preview.mp4
& $py $w rhythm preview.mp4 --edit preview.json --profile guide.json --link-video -o review.html
```

`four-shots` 只放四个不同的文件。三处内部提示对应四段。用 `plan` 是把动作设计成新的剪辑分界。想在同一个镜头里保持连续，则把 `round(动作秒 / 原时长 × 目标总帧)` 用作新动作的起点、极值或落点，不必切开画面。每次记录自己选了哪一种。节奏数据的 `basis=reviewed_visual_events` 表示手选动作，`shots` 表示相邻提示之间的间隔。切点测量与动作间隔要分开报告。

**取样边界**　默认分析前 180 秒。`--max-seconds` 最多 600，`--sample-fps` 接受 4–30，封顶源帧率。12 Hz 的采样间隔约 83 毫秒。闪一下就消失的动作改用更高采样率并回原片核实。`--min-gap` 默认 0.6 秒，密集连击可试 0.25。`--threshold` 默认 0.049，慢变化漏检时可试 0.025 并对照误检。`motion.json` 记录变化重心、范围、方向估计和可信度，`curve.csv` 是采样记录，两者放在一起。`trace` 一次接受 1–160 个事件，过多时分段或调整检测。画面方向与相机移动方向可能相反。演示文件的音轨很弱时，先听并测量，别根据底噪报节拍。

## 相同的几秒，换一镜再看

提前做 `catalog → selects`，选出经过内容和权利审核的 ID。把这个范例存为工作目录里的 `board.json`，替换 ID。故意让前后镜不变。选用足够长的片段，画面不遮脸，三次试剪才可比。

```json
{
  "format":"cineweave.board.1","name":"窗外","size":[1280,720],"fps":24,"look":"memoir",
  "slots":[
    {"role":"读书的人抬头","frames":32,"choices":["v01-003"]},
    {"role":"从视线接到树梢","frames":26,"by":"motion","choices":["v02-006","v02-023","v03-015"]},
    {"role":"回到翻页的手","frames":29,"by":"shape","choices":["v01-009"]}
  ]
}
```

```powershell
& $py $w audition pool/selects.json --board board.json --limit 3 -o choices
& $py $w compare choices --render-missing --slot 2 --title '他看见了什么？' -o choose.html
```

- `compare` 读取 `ranking.json` 和编号时间线，显示 1–5 版成片及实际成片中每一镜的中间帧。加 `--render-missing` 才会把缺失的 `option-N.mp4` 连同质检写到 `choices` 里。已有版本校验成片及时间线指纹。时间线改过就在新目录里重做。选中不同镜头可查可用的 HTTPS 来源、入点、变速与时长不足的候选。源文件的摄影方向、是否露脸、是否有字仍须实看。
- 按 1–5 或点版本名称，连看当前镜头前后约 0.7 秒。点“依次比较”按顺序各播一遍。左右键换镜。点“从头看”检查整段。`--labels` 后跟每个版本的名称，顺序按 **ranking 中的真实版本**，与候选写入的顺序可能不同。表格中的初筛代价只用于排队。
- 比较一处变化时，检查其他时间线条目和音频配置是否一致。如果三版不够，先看 `rejected`、素材重叠、速度和时长。允许缩短该镜，或换更长的素材。不要直接延长到相邻场景。页面不写回原工程，选定后沿用相应的 `option-N.json` 另做精剪。

## 从三个版本生成一部连续动效片

```powershell
& $py $w window choices --lead 2 --choice 3 --prefix '窗外，是' --labels 暖阳 春天 秋天 --brand 映序 选镜室 --height 720 -o film
& $py $w flow film/film.mp4 --sample-fps 24 --min-gap 0.36 -o performance
& $py $w trace film/film.mp4 --flow performance/motion.json --edit film/project.json --link-video --title 窗外 -o performance.html
```

- 仅当三组画面确实依次表现这三个词时，使用示例标签。`window` 检查三版节奏表、帧数、画幅和素材，找到唯一被替换的镜头。依次呈现开场词、内嵌画面、整条时间线、三种备选、最终回放、落版。回放仅用选中版画面，整条片由本机新合成声音，原声不混入。产品动效是概念演示，实际试剪在 `compare` 里操作。
- 输出固定 24 秒、24 fps、16∶9，`--height` 可选 360、540、720、1080。`--draft` 只做工程、动效和音乐。成片为 `film.mp4`，时间线 `project.json`，配方在 `recipes` 里。回放段长度随动作时刻而变，素材按段长度重新取样。想要等速，选镜预览时长要等于 `(close - play - 1) / 24` 秒，并检查对应帧。
- 可选 `--guide guide.json` 只收 12 个位置合适的人工标记。具体约束见 [动效配方](plates.md)。不合适就不用固定结构，照主题另设计动效。
- `trace --edit` 读取 `notes.camera` 的手写时刻，叠在成片实际采样曲线上。菱形是检测峰值，橙色是动作安排。两者可以不同，例如选中词语的动作很小，接下来的实拍有强烈内部运动。时间线里可以自定义 `"camera":[{"frame":22,"label":"开始推近","note":"看手指与输入框的距离"}]`，按帧升序写在 `notes` 内，保留片头片尾余量。给时间线加标记后重新导出再做核验。不开 `--edit` 则回看自动测出的峰值。
