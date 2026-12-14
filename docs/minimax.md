# MiniMax 独立配音稿

导入 `content EP… script 文件.json` 后默认附带生成MiniMax稿；也可单独运行：

```sh
./scripts/history-workflow minimax-package 'EP003_严嵩赏识的官员，为何升官后反而弹劾严嵩？'
./scripts/history-workflow minimax-check 'EP003_严嵩赏识的官员，为何升官后反而弹劾严嵩？'
```

原口播稿继续作为事实审核、字幕和锁稿依据。衍生版本保存到本集 `02_文稿/MiniMax版本/vNNN`，并复制到配置的桌面交付目录。每次递增版本。草稿也可生成，映射明确标记DRAFT_NOT_LOCKED，不能绕过正式配音任务的锁稿要求。当前命令不发起生成、不产生配音API费用，也不把试听标记为完成。

默认配置为 `production/00_项目配置/MiniMax配音稿配置.json`。新工作区缺少配置文件时采用相同代码默认值。默认建议模型 speech-2.8-hd，未视为用户实际网页选择。情绪 auto 表示让模型判断；API 中应省略 emotion 字段，不能传字符串 auto。v3 新稿默认零控制标签、零自动显式停顿；旧集 v1/v2 保留各自快照规则。叹气、笑声等不自动添加。

配音包包括纯原稿、仅含正文和控制标记的MiniMax稿、逐段文本、语气说明与JSON映射。语气说明不是待朗读文本。未获得网页上限时不猜测分页限制；分段文本按原稿自然段导出，粘贴前核对实际网页限制，不截断正文或标签。音色、速度、网页标签支持与实际试听须在正式配音阶段确认。正式 `audio-package` 仍执行原有锁稿、音色和上限校验；本功能不改写其任务映射，也不会将控制标记送入字幕。

## 官方核对记录（2026-10-29）

来源：[MiniMax同步语音合成文档](https://platform.minimax.cn/docs/api-reference/speech-t2a-http)、[官方调试页](https://solutions.minimaxi.com/debug/speech)、[Speech 2.8发布说明](https://www.minimax.cn/news/minimax-speech-28)。项目已保存文档快照；这里核验的是开放平台文档，消费端网页是否支持仍为NOT_VERIFIED。

- 停顿格式 `<#0.5#>`，范围0.01—99.99秒，最多两位小数；放在可发音文本之间，不能连续堆叠。
- 2.8 HD/Turbo明确支持19种声音标签：`(laughs)`笑、`(chuckle)`轻笑、`(coughs)`咳嗽、`(clear-throat)`清嗓、`(groans)`呻吟、`(breath)`换气、`(pant)`喘气、`(inhale)`吸气、`(exhale)`呼气、`(gasps)`倒吸气、`(sniffs)`吸鼻、`(sighs)`叹气、`(snorts)`喷鼻息、`(burps)`打嗝、`(lip-smacking)`咂嘴、`(humming)`哼唱、`(hissing)`嘶声、`(emm)`嗯、`(sneezes)`喷嚏。不能套用其他模型的标签拼写。
- 情绪通过voice_setting.emotion设置：happy、sad、angry、fearful、disgusted、surprised、calm，以及有模型限制的fluent、whisper。不要把`(sad)`或`（悲伤地说）`写进配音正文冒充指令。
- 官方API字段说明将fluent/whisper写为2.6支持，又单独说明2.8不支持whisper；官方调试页明确fluent支持2.6/2.8。这一差异尚未通过实测解决。本地校验暂只允许2.6选择fluent/whisper，默认auto不受影响。
- 官方还提供行内拼音/音标以及pronunciation_dict。此版本不自动猜测历史人物读音、不替换原文；需要校音时沿用明确的读音核对流程。

## 逐段编辑

旧版 v1/v2 可用 `minimax-package EP… --file plan.json` 覆盖指定段落；v3 必须先用 `minimax-plan` 绑定经试听的计划。script_hash 为 `history_workflow.core.digest(script.text)`，不是文件字节哈希；旧稿计划拒绝使用。offset 按替换读音后的段落 Python 字符下标计算，插入点必须在段内且不能重叠。

```json
{
  "script_hash": "当前原稿digest",
  "model": "speech-2.8-hd",
  "paragraphs": {
    "P001": {
      "emotion": "auto",
      "direction": "先交代处境，收住语气，在转折处稍停。",
      "insertions": [{"offset": 20, "tag": "<#0.5#>"}]
    }
  }
}
```

旧版 v1/v2 未提供 insertions 时采用旧默认停顿；新版 v3 默认零标记。空数组表示本段不插标记。生成时逆向移除记录的插入项，逐字校验原稿。原稿变化后 minimax-check 报告 STALE，重新生成后保留旧版。新增停顿总秒数单独记录，实际成片长度仍按真实音轨对齐，不能机械把显式停顿当作实测增量。

## 2026-11-11项目当前说书配置

仅对仍使用 v2 快照的旧集：句内0.5秒、段间0.8秒、转场1.5秒。长段句内插入沿用旧策略；转场段列表来自正文 section_start_paragraphs。历史配置与派生稿保留。这些数字不能当作实际试听通过，也不作用于 v3。

## 2026-12-11：v3自然讲述（覆盖以上旧默认）

新集默认 `pacing_version: 3`：纯正文原样生成，默认零标签，句内、段间和章节均不自动加停顿；使用自然标点和段落，保持姓名、官职、年代与因果短语连贯。历史v1/v2快照照旧执行，不在续跑时迁移。候选先按语意人工提出，不给标签数量设配额；案件中伤亡、刑讯和受害者遭遇不使用轻笑。不得往正文写 `[口语化]` 等描述，朗读要求放说明文件。

先制作平静叙述、人物关系或年代密集段、关键转折三个小样；在相同模型、音色和速度下对照纯文本与轻量候选，实际听有无突兀气声、姓名断裂、语气不当、标签被念出或被忽略，以及长时间听的舒适度。未经实际生成与试听，相关结论均为待验证。网页和模型支持分开核验；模型白名单本身不证明网页入口支持。

明确采用经试听的标签时，构造 JSON 计划，`script_hash` 绑定 `digest(纯正文)`；`support` 包括 model、model_verified、web_verified、evidence；各 `paragraphs.Pnnn.insertions` 项有 offset、tag、purpose、reason、listening_evidence、context（normal或suffering）。位置按读音替换后的Python字符偏移，须为自然标点边界、正文中间，不能堆叠或切断人名等意群。先 `minimax-plan EP名称 plan.json`，再重新校准/计算时长，最后 `minimax-package EP名称`。计划变化会使旧音频、验收、剪辑和时长失效。候选未试听时不写入计划、不进入正文；按三类段落另行保存试听任务。

正文与配音稿移除已登记插入项后逐字一致；存在读音替换时依据映射比较替换前后，不能用全局删除标签字符串冒充逐位置核对。样音语速计算先减去样音中已知的显式停顿，全文估算时将当前计划的显式停顿加一次；自然停顿已在样音语速中，不再额外叠加。没有样音或完整音轨时按假设范围预测并明确标记；不将预测、模型API文档或网页支持视作试听通过。

### 全篇音频先到、预测区间未达标时

用户已授权跳过样音并直接生成完整音频的本集，可用 `timing-full-audio 集名 本集待导入音频绝对路径` 全程解码并绑定音频哈希、纯稿哈希和当前配音包哈希。此时只采用实测时长重新计算时长门禁；`MEASURED_FULL_AUDIO_PENDING_CONTENT_REVIEW` 明确表示正文对应、网页设置及人工听审尚未通过。时长落入目标后，再运行 `lock 集名` 生成正式配音版本和任务，接着运行 `audio-arrived 集名` 收取原件。控制标签、原稿或音频字节变化会使旧回执失效。只有后续逐项核对及用户正常倍速全轨听审通过，才能运行音频验收并进入视觉制作。
