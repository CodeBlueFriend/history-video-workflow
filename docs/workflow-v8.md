# 长灯说史 V8：当前实现与使用

2026-11-10。依据 `incoming/handoff_v8_20261110` 的交接包实施。当前工作区已迁移默认配置，旧集保留原状态。本文件说明已实现的接口与实际边界，验收记录见 `reports/v8-implementation/V8实施与验收报告.md`。

2026-12-21 更新见[文稿规则 v13](story-editor.md)。新稿的段落表由 `continue-episode` 生成模板，增加资料和章节的 `basis_hash`，叙事段另填 `chapter`。正文复读在时长确认之前完成。旧集继续使用原规则。

## 架构

```mermaid
flowchart TD
    A[启动：选方向1或2] --> B[直接选题或热词研究]
    L[版本化文书、证据段、案件与库存] --> B
    B --> C[候选选择：原有EP建集]
    C --> D[来源主张、提纲、章节预算]
    D --> E[说书正文、段落证据、独立审核]
    S[真实代表样音及设置] --> T[共享时长合同]
    E --> T
    T --> F[锁稿及正式MiniMax包]
    F --> G[完整音频、真实对应及听审]
    G --> H[已有视觉、剪辑、封面及导出门禁]
    H --> I[文章与完整交付包]
    I --> J[用户手动发布]
    J --> K[独立播放数据对照]
```

| 模块 | 职责 |
| --- | --- |
| `directions.py`、`coordinator.py` | 两方向、启动会话、研究与制作集分离 |
| `library.py` | SQLite版本库、权限、证据段、库存审核、限额抓取及游标 |
| `topics.py`、`discovery.py` | 候选容量、方向子类、案件身份与选题回放 |
| `narration.py` | 说书配置、章节预算、逐段正文哈希与证据映射 |
| `timing.py`、`minimax.py`、`budget.py` | 统一读法、派生文本、真实样音、预测与成片投影 |
| `runner.py` | 领取本地动作、实际执行、记账与真实等待 |
| `core.py`、`workflow.py`、`intake.py` | 既有单集状态、审核、锁稿及音频验收 |
| `player.py`、`rendering.py`、`visuals.py` | 模式与音频策略一致性、音频验收后的视觉预算 |
| `playback.py` | 发布归因、原始指标证据、D7配对与纠错历史 |
| `migration.py` | 默认配置备份及幂等迁移，不批量改写旧集 |

程序和运行记录留在工作区。桌面继续只放单集生产资料。库位于 `production/01_选题库/资料检索库/library.sqlite3`；发布观测位于 `production/运营记录`，不参与下一集的制作门禁。

## 入口

以下命令在项目根目录执行。当前工作区已经执行迁移和交接包导入，无需重复初始化。新安装先按 README 初始化，再运行 `v8-migrate`。

```sh
./scripts/history-workflow start
./scripts/history-workflow start --direction 1
./scripts/history-workflow start --direction 2
./scripts/history-workflow start --direction 2 --subtype CASE
./scripts/history-workflow start --direction 2 --subtype FOLK_STORY
./scripts/history-workflow direct-topic
./scripts/history-workflow keyword-stories --direction 2
./scripts/history-workflow case-query 杨乃武
./scripts/history-workflow library-query 淡新
./scripts/history-workflow inventory --direction FOLK_CASE_STORY
./scripts/history-workflow next EP名称
./scripts/history-workflow continue-episode EP名称
./scripts/history-workflow run-until-blocked --episode EP名称 --max-steps 12
```

裸启动显示两个方向；明确方向后查合格库存，不调用热榜。`direct-topic` 未指定方向时兼容历史名人。方向2不强制名人关系，案件必须有稳定 `case_id`；民间故事必须交代版本与传说或文学性质。

候选不足三条时展示已有预览和缺口，不拿待审核线索补数，也不降低用户约定时长。当前真实库存尚无审核完成的可立项条目。补研究由 Codex 使用真实来源完成，CLI 不自动生成历史事实。

`next`、案件查询、资料查询和库存查询只读。启动会话与 `active_episode_id` 分开保存。继续本集优先使用显式集名，否则读取当前制作集。

## 资料和案件

```sh
./scripts/history-workflow library-import incoming/handoff_v8_20261110
./scripts/history-workflow library-record 文书或证据记录.json
./scripts/history-workflow replenish 补库范围.json
./scripts/history-workflow sweep-run 抓取任务.json
./scripts/history-workflow replenish-import 真实研究回执.json
```

记录格式为 `{ "kind": "document", "id": "稳定编号", "data": { ... } }`。可用类型为 `case`、`seed`、`document`、`passage`、`claim_evidence`、`collection`、`sweep`。内容哈希作为 revision，旧版本保留，单集采用案件时保存版本与内容快照。

文书要求标题、馆藏、定位、版本、同源分组、访问等级，并分别记录研究下载、项目分享、公开视频、文字引用权限。打开原图不等于拥有公开视频许可。带 `source_document` 的素材引用会检查所用版本的公开画面许可；无来源声明的手工图片仍须执行原有人工素材审核。

证据段绑定文书版本、页段、原文、文本类型和校读依据。OCR未校读不能放入可立项库存。主张证据另记发言者、司法阶段与支持/反对/背景关系，避免把诉状和拟判当最终事实。

`READY`种子须有完整候选、容量说明、审核者及依据，并绑定当前已校读的证据段。上游变化时库存显示需复核，历史集保留采用快照。当前未提供通用的“旧集一键采用最新来源”命令，应通过现有正文/主张修订流程逐项更新并重审。

补库范围用 `scope` 标识，`budget` 为1—50次请求，默认8。`sweep-run` 使用已登记 `collection` 的明确HTTPS URL列表，保存游标、失败和请求消耗；网络请求在工作区锁外执行。抓取结果登记为目录级线索，校读另行完成。耗尽后要增加预算需显式 `renew` 和原因。频率配置当前为空，没有创建无人值守定时任务；低水位检查和批次抓取之后，仍需研究人员核查材料。

## 说书与时长

新集快照 `STORYTELLER_ZH`，主题在固定问候之前，独立致谢在最后。历史名人侧重选择与代价，案件区分指控、调查、拟判和执行，民间故事交代流传版本。章节预算与段落表保存为结构化数据，事实与口语审核仍须真实执行者逐段阅读。

```sh
./scripts/history-workflow chapter-budget EP名称 章节预算.json
./scripts/history-workflow writer-task EP名称
./scripts/history-workflow paragraph-evidence EP名称 段落证据.json
./scripts/history-workflow timing-calibrate EP名称 样音实测.json
./scripts/history-workflow timing-use EP名称 复用样音.json
./scripts/history-workflow timing-policy EP名称 成片策略.json
./scripts/history-workflow audio-settings EP名称 实际配音设置.json
```

章节预算包含 `outline_hash` 和 `chapters`；每章包含 `id`、`listener_knows`、`new_information`、`claims`、`transition`、`units`（最小、目标、最大字数）。段落表包含 `script_hash`、`profile_hash`、按正文顺序排列的 `paragraphs`；每段绑定 `id`、`text_hash`、`nature`、`sources`、`claims`、`qualifications`。民间故事另填正文中实际出现的 `version_disclosure`。

样音导入需 `settings_confirmed`、真实设置证据、至少两类代表段落，合计120—240秒。设置包含 `model`、`voice`、`speed`、`emotion`、`pause_policy`、`segmentation`。各样本包含真实文件、对应文字、额外标签停顿秒数及实际文本对应/听审依据。程序测量音频并校验字段，不能代替真实试听。

### 单集直接生成全篇音频

用户明确选择跳过样音、直接生成整篇音频时，可为该集记录 `direct_audio_policy`，绑定授权文本、集号、当前稿件哈希和明确标注为假设的语速区间。锁稿前用有效字数、当前MiniMax停顿和该区间估算成片时长；只能标记为文本预测，不能冒称实测或声称音色/语速已确认。有效预测区间必须落入本集目标时长。全篇音频生成后，再以实际音轨解码时长替换预测并核对目标；如果不在范围内，调整成片方案并记录原因。该授权只免除试稿试音，不免除当前正文审核、主张映射或成品音频验收。

锁稿门禁应承认绑定当前资料和提纲签名的用户单集前置审核豁免。任何来源、主张或提纲变化都会使豁免失效；豁免不等于PASS审核记录，也不免除正文独立审核。

若用户明确把与当前锁稿哈希对应的完整成品音频作为验收，并确认已完整听审，可直接用该文件实测时长作本集时长基准，不再要求MiniMax代表样音。此路径必须绑定音频SHA256、正文SHA256、解码时长与用户听审回执；只报告成品音轨实测时长，不推断模型、音色、语速或按字估算速率。它只免除代表样音校准，不免除实际编码视频短样片、运动门禁、`render-profile`和`render-start`。

复用档案需 `source_episode`、`profile_hash`、`confirmed_settings` 与理由；程序核验源文件哈希后复制。实际设置改变须重校准。

估算、预算和正式MiniMax包使用同一转换与读法。成片投影为 `(原速音轨秒数−确认裁切秒数)/播放倍率+不重叠画面秒数`。问候、致谢和已在音轨中的来源卡时段不重复加时。默认要求样音推算的整个预测区间在目标档内，短稿不能静默降档。

`synthesis_hash` 绑定文字、读法、派生配置及样音设置；`projection_hash` 绑定时长目标、视觉模式与播放策略。只改投影会保留原音和内容审核，撤销旧时长验收、镜头及成片。正式收件仍需完整解码、真实对应与全音轨听审，再检查实际设置和投影时长。对应核验可由机器/ASR辅助，也可由用户全轨人工审核直接完成；用户明确确认按正常倍速完整审核通过时，不得再以未运行ASR为由阻断音频验收。执行 `audio-human-review` 记录人工审核声明、解码回执与锁稿/音频哈希，然后自动办理 `audio-accept`。

## 续跑和外部等待

本地循环可以执行锁稿、正式MiniMax包、音频收件、音频验收和交付，动作保存在单集 `00_项目记录/续跑动作.json`。写稿任务包、外部任务PENDING和网页操作说明都不算任务完成。现阶段未接通无人值守写作/审稿、生图、MiniMax网页或剪辑执行器；相关阶段返回明确等待。

同一动作的本地领取受工作区锁保护。外部任务RUNNING或上次本地执行结果未知时停止，先核对实际输出和回执。当前没有通用未知结果自动恢复命令，不应手改账本跳过核验。已完成交付按文件哈希复用，部分交接失败返回阻塞。

## 播放量对照

```sh
./scripts/history-workflow playback-plan 实验计划.json
./scripts/history-workflow playback-metric 指标口径.json
./scripts/history-workflow playback-register EP名称 实际发布.json
./scripts/history-workflow playback-import 后台观测.csv
./scripts/history-workflow playback-correct 归因纠错.json
./scripts/history-workflow playback-report
```

发布登记要求当前成片验收、实际视频哈希、账号/平台/作品ID、发布时间、方向与风格快照、配对号、声音和包装条件、投流状态及原始证据。它不执行上传。指标定义保存为独立键，变更口径须新键。原始后台证据复制到运营记录目录并核验哈希。

D7窗口为发布后168—180小时；两作品观测年龄差最多4小时。主对照按平台、账号、实验、口径、风格、声音、包装及视觉模式分组，20—25分钟档、配对时长差不超过180秒，投流、缺失、近似数、超窗和条件不一致会排除。少于6对不作领先判断。纠错保留原始记录。实验预登记目前保存规则和配对计划，导入时还没有逐字段强制匹配全部自定义计划规则。

## 当前验证边界

软件测试使用临时目录、合成正文和合成音频。真实来源试点访问了《淡新档案》一件民事文书的原图，并核读局部批语；《名公书判清明集》卷九访问了文本层，尚待底本校录。两者均未完成整案长档容量审核。

当前没有新增正式锁稿，没有真实MiniMax校准样音，也没有新增音频听审、图片、剪辑或平台播放数据。交接包要求的新30—40分钟集、两方向实际写作与完整端到端验收仍待执行；继续制作需要先选定新集并取得真实样音。详见31项验收对照及恢复入口。

## 案件背景与说书停顿更新
2026-11-11采用[案件说书背景与停顿设计](case-narration.md)：CASE使用STORYTELLER_ZH v2开场年代地点与人物入场证据校验；MiniMax v2分层停顿、新集配置快照，旧样音随文字/停顿变化失效。机械校验不替代独立编辑与真实试听。

### 用户明确授权的完整音频验收
如用户明确授权把一条完整录音直接作为本集验收，并已明确报告全音轨人工审核完成，可通过`audio-human-review`登记对应与听审。记录必须绑定当前script hash、原始音频sha256和完整解码实测时长，且投影时长落入本集目标范围；文件变化、正文变化或人工审核未通过都会失效。不得据此伪称标准timing sample校准完成、网页模型设置已确认或ASR逐字转写完成。该人工优先路径自动建立正式音频验收并放行视觉队列；未获得用户人工通过声明时，继续使用正式audio-arrived/verify-asset/audio-accept门禁。
