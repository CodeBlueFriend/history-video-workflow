# V8 累计更新

新建正式集采用[文稿规则 v13 和独立复读流程](docs/story-editor.md)。运行 `./scripts/history-workflow script-check EP编号_集名` 可只读定位旧稿里的重复、难读句和证据问题。

新建稿件默认采用 MiniMax 自然讲述规则 v3：生成稿默认没有控制标签或自动停顿；经网页能力核验和实际小样试听后，才可通过 `minimax-plan` 绑定少量语义标签。旧集保持原配音快照，使用 `minimax-upgrade` 显式升级。操作和验收状态见 [MiniMax 配音说明](docs/minimax.md)。

当前工作区已启用双方向菜单、版本化资料与案件库、样音时长合同、说书证据映射、有限续跑和独立播放量对照。使用、迁移与实际验证边界见 [V8说明](docs/workflow-v8.md)。旧集保留原快照；真实MiniMax样音、全片听审及新集端到端验证仍按证据执行。

# V6流程升级

新增入口、音频收件与证据门禁见 [V6使用说明](docs/workflow-v6.md)。启动研究任务由Codex实际执行，命令不生成虚构候选或审核。

# 历史视频内容生产工作台

用于管理历史视频的选题、资料与主张、稿件审核、配音交接、剪辑计划、交付版本及制作预算。支持多个候选选题供选择，选定后补充个人想法，并将内容要求带入创作和审核。

这是本地命令行工作台，不是全自动视频生成服务。创作、联网研究、独立审稿、网页配音和视频剪辑需由人工或外部工具实际执行，再导入记录。附带可选的 Qwen3-TTS 工具；主工作流无需下载模型。

## 每次启动阅读建议

每次运行工作台会显示素材检索与故事筛选建议：优先名人关联的具体故事，结合地方志、笔记野史、文集书信等资料，从故事卡筛出候选供使用者选择。建议无需确认；普通命令的提示写入 stderr，stdout 仍保留 JSON。

完整阅读：[素材检索与故事选题建议](docs/story-sourcing.md)。无需初始化也可运行 `./scripts/history-workflow startup-guide`；`--help` 同样显示建议。

## 今日头条文字版

正式视频验收后增加专项文章改写：从锁稿整理成完整阅读稿，交付Markdown、带复制按钮的HTML排版预览及结构化JSON，与封面和视频发布资料一起保存。CLI建立改写任务、校验版本并排版，创作助手完成实际改写和审核；当前手动上传，后续可基于同一数据接自动上传适配器。详见[文字版工作流](docs/toutiao-article.md)。

## 发布文案与视频标签

每集锁稿后自动建立发布包草稿。创作助手从锁稿提炼简介和悬念，通过 `publication-package 集名 --file 文案.json` 生成一份各平台发布资料汇总及结构化JSON，封面放在同包的封面目录。发布标题与视频完整标题逐字一致，吸引句单列为可选副标题文案；改标题、改稿或修改生成文件后，`publication-check` 会要求重新生成。程序只准备资料，不执行发布。详见[发布文案包说明](docs/publishing.md)。

默认支持抖音、B站、西瓜视频、今日头条、微信视频号、快手、YouTube、小红书、支付宝、拼多多。每周保存本地热点快照，结合锁稿和账号定位筛选相关标签，保留采用/排除依据；缺失、过期及无关热点不会直接采用。每集默认交付四套通用封面及喜马拉雅方形封面：竖屏3:4、9:16，横屏4:3、16:9。见[标签与每周执行流程](docs/platform-tags.md)及[官方推荐规则与出处](docs/platform-recommendations.md)。

各平台收益计划、查看入口及待办也写入同一发布包，公开规则与本账号资格分开记录。每周复查门槛、原创/AI内容和首发限制；超过7天提示重查，索引变化使旧包过期。详见[长视频收益计划与参与路径](docs/platform-monetization.md)。程序不自动报名、签约或推算收入。

## 快速开始

需要 Python 3.12。接收媒体、测量音视频时需要 ffmpeg/ffprobe。

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-workflow.txt
./scripts/history-workflow init --output-dir "$HOME/Desktop/历史故事长篇"
./scripts/history-workflow v8-migrate
./scripts/history-workflow start
```

最后一步显示选题方向。用 `./scripts/history-workflow start --direction 1` 选择历史名人，或用 `--direction 2` 选择民间故事与案件。已有 V8 工作区更新代码后运行一次 `v8-migrate` 即可。选题及立项见 [V8 工作流](docs/workflow-v8.md)。Windows 可使用 `.venv/Scripts/python -m history_workflow` 替代 shell 入口。

- [故事线历史与重复检查](docs/story-history.md)（人物可重复，故事线不能重复，样片与测试排除）
- [说书式口播编写规则](docs/workflow-v5.md#说书式口播编写)（背景铺垫、人物入场、情境二创与口播/考据分开）
- [完整工作流与输入格式](docs/workflow-v5.md)（含通用比例封面规格与像素验证）
- [可选本地配音工具](docs/local-tts.md)
- [上游接口记录](docs/upstream.md)

程序和运行数据保存在工作区；桌面仅放交付资料。`production/`、`reports/`、音视频、模型、字体及凭据不提交到仓库。用户自己的资料和生成内容由使用者保管。

## 验证

```sh
.venv/bin/python -m pytest tests/test_workflow.py tests/test_budget.py tests/test_topics.py tests/test_guidance.py tests/test_story_history.py -q
```

测试使用合成数据，验证状态失效、审核门槛、选题选择、追加想法、素材交接和预算计算，不证明历史真实性、音质或最终视听质量。TTS 测试需要安装完整可选环境。

启动预算按口播稿有效字数估算视频时长，不用上传音频时长替代；人工网页配音的生成耗时和费用排除。没有模型用量回执或单价时，算力成本保留未知，不把运行时间等同算力费用。

## 许可证

代码采用 [MIT](LICENSE)。第三方依赖、模型、字体及使用者导入的素材遵循各自许可证；MIT 不授予这些第三方内容的权利。

`reference/` 保留工作流设计与空白模板作为初始化输入；其中的历史设计描述不代表当前已实现能力，实际行为以本 README 和工作流使用说明为准。

## 时长与正文配图

新正式集默认15—60分钟，最大一小时。正文配图预算提高到每分钟约1.5张、最低12张；开场、核心事件、转折和结局要分别规划关键图片，并校验其与段落及实际镜头的对应关系。详见[画面资源规划](docs/visual-planning.md)。

MiniMax独立配音稿：导入口播稿时自动附带，或使用 `minimax-package` 单独生成。详见[使用说明](docs/minimax.md)。

## 单场景播放器交接

新增可选[豆包＋Jianying Editor播放器版本](docs/player-version.md)，复用封面与完整旁白，节省多图生成。输出交接素材与本地预览，不自动剪辑，也不冒充剪映原生工程。


2026-11-02封面规格更新：每集默认交付五套，保留16:9、4:3、3:4、9:16四套通用封面，新增喜马拉雅1:1方形封面。项目交付1080×1080 PNG，满足用户指定至少500×500、文件严格小于10MB（按10,000,000字节检查）；文件名为“喜马拉雅封面_1080x1080.png”。仅主标题和已有副标题，不添加平台角标。新集自动快照，旧集显式refresh并保留历史；逐图核验标题、人物、像素、字节及哈希。此项是封面适配，不自动增加发布平台或执行上传。


### 热门词条雷达

`./scripts/history-workflow radar refresh` 更新公共词库；`radar show` 查看，`radar inspect KW-...` 查证据，`radar favorite --report-id REPORT-... --index 3` 收藏。默认启动直接研究至少3个候选，不调用雷达；明确“热词找故事”才进入 keyword-stories。选词可进入独立故事研究，选故事后才建集；不自动采用到发布。

当前百度公开热榜适配器已接通，抖音未配置。桌面词库在“历史故事长篇/01_选题库/热门词条库”，工作区保存权威与原文。字段回放测试不等于人工分类准确率验收；详见 [使用与边界](docs/keyword-radar.md) 和 [验收记录](docs/keyword-radar-acceptance.json)。

双入口、词到故事与迁移说明：[V3操作指南](docs/topic-discovery-v3.md)。
