# V6 串行工作流

V6保留原有Episode、原子JSON、历史版本、CLI锁和审核接口，新增薄编排。正式顺序为：研究候选 → 用户选择 → 资料/提纲前置审核 → 文稿独立复审与锁稿 → MiniMax正式稿 → 网页音频收件/验收 → 实际锚点、正文图、四比例封面 → 外部剪辑 → 技术证据及完整视听验收 → 文章与本地发布资料。当前没有自动发布、收益报名或签约功能。

## 启动与选择

```sh
./scripts/history-workflow start
./scripts/history-workflow next
./scripts/history-workflow topic-options /absolute/path/options.json
./scripts/history-workflow topic-select BATCH_ID CANDIDATE_ID
./scripts/history-workflow activate 'EP001_实际集名'
```

空CLI等同start，`--help`保持帮助。start保存新的研究会话，输出当前选题偏好、启动建议、故事历史和字段清单；不会替用户选择，不会续做旧集，不会在没有文稿时计算预算。Codex应接着实际研究并展示至少3个合格候选，不能把研究任务JSON冒称候选已完成。

正式候选新增必填字段：`celebrity_relation`（无关联时说明合理原因）、`suspense`、`sources_boundary`、`fiction_boundary`、`duration_seconds:[900,1800]`。同时保留id/title/summary/angle/story。`examples/topic-options.json`只说明格式，不能当实际研究成果。正式集区间必须满足900≤minimum≤maximum≤3600；短测试明确`--sample`。重复选择同一候选恢复已有集；补充想法使用idea。

会话保存于工作区`00_项目配置/流程会话.json`。next优先返回尚未选择的新会话；明确activate或next指定集名后按该集继续，不按编号大小猜测。

## 稳定目录

配置output_dir后，立项立即创建23个约定叶子目录。`ensure-layout 集名`只补缺失，保留用户文件。文稿位于`01_故事文稿`，音频位于同级`02_音频素材`，固定投递口是`02_音频素材/待导入`。四比例封面、文章、剪辑文档和成片目录同时预建，空目录不算完成。

桌面只保存生产资料、音频输入和说明。权威状态始终在工作区。旧r版与旧MiniMax目录保留；不会递归把历史交付目录当音频inbox。deliver仍保存独立历史版，并向稳定目录复制带哈希后缀的生产文件，不覆盖已有用户文件。

## 写稿、锁稿与恢复

正式content script和writer任务都要求当前evidence/outline前置审核；正文审核不能事后替代。锁稿继续核验真实独立复审、问题闭环和文稿有效字数时长。

lock完成正文锁定后依次生成计划文档、发布草稿、MiniMax稿。发生后半步骤失败时返回`completed/pending/failed/resume_action`，再次lock复用已完成部分，不重新改变锁稿时间。相同阶段、相同输入的完整文档复用。handoff归档失败也可重试。

MiniMax草稿只在工作区预览。只有有效锁稿才向桌面交付正式稿和任务指纹。相同输入复用；新计划或正文版本生成新版本。网页支持与试听状态继续如实保持未核验。

## 音频收件与验收

```sh
./scripts/history-workflow audio-arrived 'EP001_实际集名'
./scripts/history-workflow audio-arrived 'EP001_实际集名' --file /absolute/path/mapping.json
./scripts/history-workflow verify-asset 'EP001_实际集名' /absolute/path/audio-review.json
./scripts/history-workflow audio-accept 'EP001_实际集名'
```

只在唯一当前任务和inbox唯一可用文件时自动映射。多文件、多个任务或文件放错在本集根/文稿上层时，提供明确映射，不选最新：

```json
{
  "task_id": "当前正式配音任务中的task_id",
  "confirmed_mapping": true,
  "evidence": "实际核对版本和任务的依据",
  "rights": "实际来源与使用条件",
  "files": [{"id":"A001","file":"/absolute/path/audio.wav"}]
}
```

收件排除隐藏、临时、空文件、符号链接和观测期间变化的文件。以ffmpeg完整解码、测量、哈希并复制原件；用户原文件不删除。机器解码成功仍然需要正文对应和完整听审。相同任务/哈希重复事件复用收件回执，不重复启动付费任务。

正式音频review在原checks基础上须附`quality_evidence`，分别含`audio_decode`、`audio_alignment`、`human_listening`。音频对应核验不强制依赖ASR：Codex/机器比对可辅助；用户已完整听审并确认通过时，人工审核可同时满足对应核验与听审，不应等待机器转写。用 `audio-human-review` 登记用户明确确认并自动运行 `audio-accept`：

```sh
./scripts/history-workflow audio-human-review 'EP001_实际集名' --asset A001 --declaration '本集音频已按正常倍速完整人工审核通过。'
```

此命令保留用户声明和当前音频/锁稿哈希，仍执行ffmpeg完整解码、锁稿绑定与时长校验；只有用户明确表示全轨审核通过时才可调用。单纯“文件已上传”不能代替审核。若审核发现问题，继续使用 `verify-asset` 提交人工修正/问题记录，不得按通过登记。

每项包括：

- `input_hashes:{"audio":"音频sha256","narration":"digest(纯正文)"}`。
- `method`、`scope`、`tool_or_person`、`checked_at`、`result`、`limitations`。
- `evidence_locator:{"path":"本集相对证据路径","sha256":"真实证据文件sha256"}`。
- 全音轨听审须为`method:HUMAN, scope:FULL, speed:1`，由实际听审者提交。机器比对不能替代。

程序只校验证据文件和绑定，不能证明一份人工声明本身真实；不得制造审核记录。audio-accept只在全部任务当前有效、段落覆盖完整、时长符合预期并通过审听后生成验收指纹。

## 视觉任务与外部回执

```sh
./scripts/history-workflow visual-tasks 'EP001_实际集名'
./scripts/history-workflow job-create 'EP001_实际集名' /absolute/path/job.json
./scripts/history-workflow job-start 'EP001_实际集名' /absolute/path/job-id.json
./scripts/history-workflow job-import 'EP001_实际集名' /absolute/path/receipt.json
```

音频验收自动建立audio-anchors/body-images/covers待执行任务；这是真实待办队列，不是已生成画面。job-create使用`task_type/actor/tool`绑定执行者和工具，可用`operation_id`重试，明确`regenerate:true`才另建任务。job-start校验当前音频和前置任务，按锚点→正文图→封面→实测计划→外部剪辑串行领取。调用生图或剪辑工具前必须执行该门禁。

新立项在开始外部剪辑前还须锁定最终输出规格并验收短样片。先导出5—90秒样片，确认画面、字幕、运动、音频、兼容性和体积评估后，用`render-profile`导入回执；这一步不等于全片渲染。样片通过后才允许领取`external-edit`任务。

```sh
./scripts/history-workflow render-profile 'EP001_实际集名' /absolute/path/render-profile.json
./scripts/history-workflow render-start 'EP001_实际集名' /absolute/path/render-start.json
./scripts/history-workflow export 'EP001_实际集名' /absolute/path/export-receipt.json
```

`render-profile.json`包括`settings`（`resolution`、`frame_rate`、`video_codec`、`quality`、`audio_policy`）、样片文件路径、六项全为true的`checks`、`reviewer`和`notes`。`render-start.json`首次使用`{"reason":"INITIAL","notes":"..."}`。导出回执须包含返回的`render_attempt_id`并且实际`settings`与冻结档位完全一致。相同规格已有成功全片后禁止再次渲染；仅有质量失败证据时允许同档重渲染。修改规格须重新做短样片并写`change_reason:USER_CHANGED_SPECS`及原因；渲染失败用`render-abort`登记回执，再带依据以`FAILED_RENDER`申请恢复。

实际创作与工具调用由Codex/外部执行者进行，CLI不内置LLM或生图API，不在后台假装执行。回执包含job_id/input_hashes/actor/tool/state/completed_steps/pending_steps/outputs/evidence/errors/resume_action。outputs必须指向可核验的本集相对文件和哈希；外部链接保存在evidence。完成回执不能有未完成步骤。已处于RUNNING的任务不可再次job-start；先导入当前回执，再按PARTIAL/FAILED状态恢复，避免调用方重复触发付费生成或编码。新集全片导出须先取得渲染执行权并严格使用冻结档位。

素材采用仍走asset/verify-asset；图片、封面、镜头计划直接入口同样检查有效音频指纹。任务完成本身不会把素材标成已审。正式封面必须绑定cover_target和publication_title，并有全部四比例实图、尺寸/哈希及逐套审核。

## 状态与最终证据

status/check/next按当前证据计算phase和下一步，旧status仅作兼容投影；不再凭FINAL_ACCEPTED文字解锁文章。只读查询不创建预算或修改集状态。正式视频验收与整包交付是两项结论。

`quality-evidence 集名 record.json`登记当前导出的检查。输入绑定为`{"production":"production_hash","video":"视频sha256"}`。正式accept除旧检查外要求media/audio/subtitles/font/motion/boundaries/full_playback/human_listening/archive_restore九类当前证据，以及`quality_evidence_hash`（按check_type映射当前记录后digest）。

字幕必须ALL_CARDS范围，text/segmentation/timing全部实际核对，并链接artifacts.srt/caption_cards；字体须actual_font匹配冻结的本集批准字体，链接render_font_log；运动、边界和恢复分别链接render_samples/boundary_report/restore_report。所有关联产物使用相对路径+sha256，变更后失效。正常速度全片通看与听审要求HUMAN/FULL/speed=1，首中尾抽帧不能代替。

`delivery-check 集名`分别报告copy_ready、visual_complete、video_accepted、article_ready和local_delivery_ready，并列缺项。即便删改清单省略文件，四封面、文章三格式、10平台文案、收益公开资料、最终文档和视频仍逐项必检。账号资格仍为NOT_VERIFIED。EP002既定的提前文章例外保留，其余正式文章在有效视频验收后制作。

## 旧集恢复

```sh
./scripts/history-workflow reconcile 'EP002_实际集名' > /absolute/path/reconciliation.json
./scripts/history-workflow legacy-adopt 'EP002_实际集名' /absolute/path/adoption.json
```

reconcile只读列出核心记录、外部说法、可访问媒体、哈希和实测时长，不补审核、不迁移状态。legacy-adopt需要reconciliation_file/reconciliation_sha256/input_hash/mapping_evidence/assets；每个asset仍通过普通版本、映射及音频先行门，成功部分与失败部分分别回执。没锁稿、音频未验收或版本不能证明时，旧媒体保留待采用，不重复生成。

生产旧集没有在这次开发中自动迁移。实际全链路生产验收仍须选定真实素材完成，单元测试不代表史实、声音或画面审核。


2026-11-02封面规格更新：每集默认交付五套，保留16:9、4:3、3:4、9:16四套通用封面，新增喜马拉雅1:1方形封面。项目交付1080×1080 PNG，满足用户指定至少500×500、文件严格小于10MB（按10,000,000字节检查）；文件名为“喜马拉雅封面_1080x1080.png”。仅主标题和已有副标题，不添加平台角标。新集自动快照，旧集显式refresh并保留历史；逐图核验标题、人物、像素、字节及哈希。此项是封面适配，不自动增加发布平台或执行上传。
