# 21 帧还是 42 帧

打开 [first.json](../assets/examples/first.json)。它只有一个镜头，72 帧。这里试一个剪辑问题：在同一个“咔哒”声上，让四个字刚好站稳，还是让它们继续移动？

1. 先按 [README](../README.md) 导出 A 版，保留 `first.mp4` 和 `cut.json`。
2. 复制时间线为 `slow.json`。只把主标题下的 `"anim_frames": 21` 改成 `"anim_frames": 42`。第二行英文的 `start` 和声音里的 `time` 都不改。
3. 在原来的 PowerShell 会话中执行下列命令。其他终端用 README 中相应的 Python 和脚本路径。

```powershell
& $py $w check slow.json
& $py $w render slow.json -o slow.mp4
& $py $w qc slow.mp4 --edit slow.json -o slow-check
```

每秒 24 帧，所以两版动画分别占 0.875 秒与 1.75 秒。点击声写在 0.824 秒，约在第 20 帧附近。两个版本都在第 19 帧开始揭开英文。

下面是这次合成试验的实际抽帧，两组都取第 3、20、36 帧，帧号从零开始。两版都成功解码 72 帧。看中间一格，B 版的标题字距还在收紧。

**A · 21 帧**

![A 版](../assets/examples/first-strip.jpg)

**B · 42 帧**

![B 版](../assets/examples/slow-strip.jpg)

先静音，暂停在第 20 帧，观察哪一行最吸引注意。再闭眼听一遍，记下你觉得标题应该停住的瞬间。最后把声音和画面合起来，检查延长动作有没有影响读字。即使两份报告都解码了 72 帧，这个问题仍要靠观看来回答。

## 延伸阅读

[PySceneDetect 的自适应检测器](https://github.com/Breakthrough/PySceneDetect/blob/main/scenedetect/detectors/adaptive_detector.py)和 [auto-editor](https://github.com/WyattBlue/auto-editor) 是研究镜头变化与时间线处理的外部参考。这里的练习不需要下载这些仓库。
