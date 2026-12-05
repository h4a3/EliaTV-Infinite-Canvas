---
name: minimax-h3-official
description: MiniMax H3（海螺 3.0）官方提示词格式。把想法转成 H3 的三字段结构化文档（integrated_multimodal_description / overall_soundscape / non_diegetic_music），带时间戳镜头、说话人 ID、对话标签与参考素材分工。适用于要用 H3 / 海螺生成带原生音频的视频。
source: MiniMax 官方 H3 提示词指南（官方仓库提供 h3-prompt-writing skill：base-en.txt / ref-en.txt）· 本文件依据官方格式与公开实测整理
---

# MiniMax H3 官方提示词格式

H3 是**全模态生成模型**：文本、图片、视频、音频进同一个上下文，输出**带原生立体声的视频**（音画同帧生成）。
**没有独立的音频阶段，也没有负面提示词字段** —— 这两点决定了下面所有写法。

---

## 一、硬约束

| 项 | 值 |
|---|---|
| 时长 | **4–15 秒，整数秒**（部分渠道文本/图模式上限 5–10s，默认 8s；参考模式 5–15s） |
| 帧率 | 24 FPS |
| 分辨率 | 默认 768P；2K 需用 H3-Regenerate-2K（仅 API） |
| 提示词长度 | 官方示例 **300–700 词**；上限 7,000 字符 |
| 画幅 | 21:9 / 16:9 / 4:3 / 1:1 / 3:4 / 9:16 或 adaptive（**文生视频不支持 adaptive，必须显式指定**） |
| 参考素材 | ≤9 图 + ≤3 视频 + ≤3 音频，**总计 ≤12 个文件**；每类媒体总时长 ≤15s |
| 音频 | 32kHz 立体声，与画面同帧生成 |

> **参考越多不一定越好** —— 会增加路由复杂度，不是越多越准。

---

## 二、三种模式（由"挂了什么"决定，不是下拉框）

| 挂了素材 | 模式 | 提示词**只需要**写 |
|---|---|---|
| 无素材 | **T2VA**（文生） | 全部：主体、场景、风格、运镜、声音 |
| 一张图（作为**首帧**） | **I2VA** | 帧与帧之间的**运动**，不是画面描述 |
| 首帧 + 尾帧 | **FL2VA** | 起点到终点的变化 |
| 只给尾帧 | **L2VA** | 倒推的运动过程 |
| 图片/视频/音频当**参考**（非首帧） | **Ref2VA** | 每个素材的**明确分工** + 你要虚构的场景 |

**经验法则**：手上只要有素材，默认走 **参考模式**。想让图片"原样动起来"= 首帧模式。

---

## 三、三字段输出结构（官方格式）

```
integrated_multimodal_description: <画面与动作，含时间戳镜头>
overall_soundscape:             <环境音与拟音>
non_diegetic_music:             <非画内配乐；不需要就写 N/A>
```

### 最小可用示例（官方十行版）

```text
integrated_multimodal_description: Cinematic, live-action. [Shot 1] A woman in her late twenties sits on a sunlit sofa, a matte-green skincare bottle in hand. The camera pushes in, small amplitude, slow speed. She is visible on screen and says: "This is the one product I repurchase every year." At 00:05.500 she sets the bottle down.
overall_soundscape: Quiet room tone, faint traffic outside, soft fabric movement, gentle contact of the bottle on the table.
non_diegetic_music: N/A
```

---

## 四、六条核心原则

1. **给每个参考素材指派一个明确职责**
   不要让模型猜。写明：`Image 1 提供产品外观，Image 2 提供人物面部特征，Video 1 提供运镜，Audio 3 提供人声轨`。
2. **用时间戳控制节奏**
   即使短片也写 `[0s-3s]`、`[3s-8s]`。实测带时间戳的提示词对节奏控制提升明显。
3. **视觉指令与听觉指令分开写**
   音画同帧生成，混在一起会让模型困惑。
4. **要清晰可读的文字就写出来**
   想让品牌名/标语出现在画面里，把文字**完整拼写**进提示词并加约束：
   `must be rendered accurately without typos or extra text`
5. **写硬锁与排除项，但用自然语言**
   H3 没有独立负面词字段，用肯定句描述目标状态、删掉冲突指令。
6. **写"制作单"而不是"场景描述"**
   官方示例都是长而结构化的；短提示词是官方手册明确点出的失败模式。

---

## 五、常见问题对照

| 现象 | 原因 | 改法 |
|---|---|---|
| 成片很静 | 只写了外观，没写时间内的变化 | 加一段动作序列 + 一条运镜指令 |
| 首帧漂移 | 该用首帧模式却用了文生视频 | 切到 Start & End Frames 并上传首帧图 |
| 参考模式提交失败 | 只传了音频，或没有图/视频 | 参考模式至少要 1 图或 1 视频 |
| 参考素材角色混乱 | 没说哪个文件管哪部分 | 用一句话点名素材及其职责 |
| 结尾几秒崩坏 | 短片里塞了太多动作 | 减少节拍，或在 15s 内延长时长 |
| 语音变成乱码 | 台词过长 | 台词控制在 8 词以内并标注说话人 |

---

## 六、写作自检

- [ ] 三个字段齐全，`non_diegetic_music` 不需要时写 `N/A`
- [ ] 时间戳**严格递增**且落在总时长内
- [ ] 每个参考素材都有一句明确分工
- [ ] 视觉与听觉分开
- [ ] 有一个**明确的结尾状态**（ending state）
- [ ] 通篇检查过，没有互相冲突的指令
- [ ] 台词用引号包裹并标注说话人
- [ ] 长度足够定义镜头，但动作顺序仍然清晰