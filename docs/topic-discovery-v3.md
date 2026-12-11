# 长灯说史双模式 V3

默认直接选题，热词研究是显式入口。按用户提供的完整V3包增量实施，原包存 incoming/keyword_radar_v3。原视频资料/提纲、锁稿、MiniMax、音频验收后视觉、完整目录及成片审核链不变。

## 两个入口

```sh
./scripts/history-workflow start
./scripts/history-workflow direct-topic
./scripts/history-workflow keyword-stories
./scripts/history-workflow radar refresh
./scripts/history-workflow continue-episode
```

start/direct-topic 不调用雷达或热点预算；直接模式返回真实资料研究任务，由Codex按偏好、story-history研究并用topic-options保存至少3个合格故事，不能将任务包冒称三个候选。keyword-stories 返回合格卡，等选词；0条时给切换动作，不能自动出常青故事。radar refresh 只更新词库。当前只有CLI，无新增网页应用；上述命令是两独立入口。

默认配置 `00_项目配置/选题双模式配置.json` 的 default_mode=direct_topic；用户明确改配置才改变默认。`start --mode ...` 只改变当次请求。`continue-episode` 直接用active_episode_id；`next` 仍可显示直接选题任务，不要用它替代明确的继续本集。

## 词到故事

1. `radar inspect KW-...` 查看原始记录与 account_input_hash；有真实审核证据后 `radar account-review 文件.json`，资格由程序重新计算，不信任usable字段。
2. 用户明确选词后 `research-start 输入.json`。报告词输入为 report_id + card_id，卡ID对应固定版本；手动词输入为 term + 下述账号依据，无需扫App。
3. `research-show RESEARCH-...` 恢复明确会话。先检索历史事件和既有故事库，再有据拓展冲突、视角与提纲，不生成全部候选完整稿。
4. `research-import RESEARCH-... 结果.json` 导入研究卡。真实检索回执按 request_id、query、tool、at、result_ref 记录；最多8次、初次后最多2轮补充。外部检索由Codex执行，程序不伪造网络研究完成。预算按提交回执核算，不是对外部工具的全局拦截器。
5. 少于3条READY展示实际研究卡与缺口，不能形成正式批次。足够时 `research-batch RESEARCH-... 批次ID`，等待用户选故事，再 `topic-select 批次ID 故事ID`；复用原建集与完整目录。

研究导入顶层字段：selected_hash（研究会话返回）、base_revision、receipts数组、cards数组。每张研究卡包含：

- option：沿用topic-options的id、title、summary、angle、celebrity_relation、suspense、sources_boundary、fiction_boundary、duration_seconds、story完整档案。
- historical_subject、relationship_type（same_object/documented_relation；类比只能待查）、relationship_claim、relationship_evidence。
- core_conflict、outline_summary、source_refs、disputes、adaptation_boundary。
- original_topic_promotion：NOT_APPROVED / NOT_APPLICABLE / NEEDS_CONTENT_REVIEW。不能因同人物或研究关系成立就批准原热话题推广。

证据数组每项包含真实url、locator、excerpt。程序检查完整性与版本、执行本地故事查重，不能仅凭字段齐全证明史实；Codex仍须真实打开资料并核查。研究卡可不足或有缺口；只有资料与关系齐全、通过原候选规范及去重的卡才READY。新证据保留旧版本。

账号依据字段：object_kind（配置允许类型）、historical_subject、era_identity、relationship_type（same_object/documented_relation）、context_matches、entity_resolved、context_evidence、why_account、scope、limitations。卡审核另有keyword_id、input_hash、executor、method及usage（title、description、plain_keyword、original_topic_permission）；字段必须描述具体历史对象和真实语境，不能只填泛泛人性或同姓谐音。

## 共享推荐门与来源

账号画像、词条/实体、观测、来源审核和规则版本共同绑定审核哈希；变更后重新核验。所有默认show、refresh、缓存复用和导出走同一资格函数。旧V1可用标志不生效；旧原始数据与收藏保留。

A仅自身有近期核心App信号的精确词。B须父内容的近期关注窗口、主体证据及精确提取片段，复制词不继承播放或点赞。历史相关但热度未核进入独立备选。未知身份、无用法、无依据、无关泛榜不占首页。

抖音/微博的榜单与历史垂直路径由 app_discovery.py 执行有限只读OpenCLI命令，每平台每轮最多1次榜单与1次种子检索（每平台垂直预留上限3次，不强制用满）；失败也遵守请求间隔，无登录/发布/写账号动作。输出保存原文及返回状态，尚未核验CLI指标时间语义时只能LEADS_ONLY，不自动变成热词。百度保留辅助来源，不能替代两核心App覆盖。

2026-11-03开发实测四条核心命令全部20秒超时，未拿到App数据。不能声称两App已接通。程序执行超时设为15秒；没有恢复浏览器会话或新证据前，不声明A/B真实效果验收通过。App原始结果解析和人工核对可经现有JSON导入、source-review和account-review进入共享门，不能靠“命令存在”升级可信度。

`radar source-review JSON` 供真实人工核对来源使用：snapshot_id、input_hash（快照对象digest）、method=human、executor、evidence数组、scope、metric_semantics、surface。必须有原始内容、合法来源域与近期时间。这个入口保存审核声明，不代表程序独立执行了人工核验；不得由模型冒填human。不签发已验证平台话题，平台话题用法继续待单独核验。

## 输出与迁移

公共桌面目录保持不变，新增A/B词表、逐词使用映射、账号可用报告、历史备选和来源缺口。原始泛榜只在工作区权威与按次审计记录中保留；当前主报告/CSV只展示合格词，不删除旧收藏。

研究权威在 `01_选题库/词条研究`，桌面副本在公共词库的“故事研究/会话ID”。不写生产集进度。选故事后creative_brief保存固定研究来源、报告/card/keyword版本与观测；之后词库更新不静默改本集。

迁移仅新增双模式配置、备份并更新雷达配置、重建可用视图。旧流程会话与旧候选不回写；已在制集不更名、不改素材或审核状态。历史设计原文保留并标明已被V3替代，防止旧说明再次强制启动雷达。

## 验收限制

回放是合成软件测试，不是人工金标准。真实抖音/微博三时点样本、模型分类真值、平台话题存在性和完整端到端研究内容验收仍未完成。已实现的是可执行的路由、限额、证据/版本门、卡片筛选、研究导入、去重及建集交接。尚无自动史料研究模型服务；Codex按任务包执行真实研究，不能把research-start的任务状态当作已找到故事。
