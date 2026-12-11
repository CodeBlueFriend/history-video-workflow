> 当前入口和推荐门禁以 [V3说明](topic-discovery-v3.md) 为准；本文保留底层数据契约。

# 历史热门词条雷达 V1

开发依据：用户提供《长灯说史_热门词条雷达设计_V1.md》（2026-11-03）。

## 使用

```sh
./scripts/history-workflow radar refresh
./scripts/history-workflow radar refresh --operation-id my-refresh-001
./scripts/history-workflow radar show
./scripts/history-workflow radar show --object-type 人物
./scripts/history-workflow radar show --report-id REPORT-...
./scripts/history-workflow radar inspect KW-...
./scripts/history-workflow radar import /绝对路径/采集包.json
./scripts/history-workflow radar import-csv /绝对路径/表.csv --metadata /绝对路径/元数据.json
./scripts/history-workflow radar import-hotspot SNAP-...
./scripts/history-workflow radar add /绝对路径/词条.json
./scripts/history-workflow radar review /绝对路径/审核.json
./scripts/history-workflow radar favorite --report-id REPORT-... --index 3 --reason 待研究
./scripts/history-workflow radar favorite --report-id REPORT-... --keyword-id KW-... --remove
```

V3已撤销强制先雷达：空命令或 `start` 默认直接创建选题研究任务，不调用热榜；`keyword-stories` 才调用雷达并等待选词。后续仍须由执行助手真实研究至少3个候选并用 topic-options 保存。程序不冒充已生成候选。独立 radar 命令不建选题会话、不建集、不改已锁稿、配音、图片、封面或发布字段。收藏只改变公共词库。

`show --object-type` 给出 `filtered_summary`，序号收藏始终引用原报告 `summary` 的固定顺序；筛选后宜用词ID。旧报告不可变，仅代表生成时判断；当前时效使用不带 report-id 的 show。

## K0 基线核对

- 长视频工程 `history_workflow/hotspots.py` 只是 subprocess 入口。
- 相邻 `../抖音热点抓取/hotspot/acquisition.py` 只有手工JSON导入、解析、回放；collect 返回 NOT_CONFIGURED。无可复用的自动抓取实现。
- 原工程以 SQLite documents 表保存快照，原文在 `01_选题库/热点中心/production/00_原始快照`。新模块复用该原文目录；旧库使用只读连接导入，保留 snapshot_id 和原始文件引用，不复制整套数据、不写旧数据库。
- 词库对象用本项目 core.exclusive 锁和 core.write 原子写入；state.json 是词库唯一权威。未另建账号、服务、调度器或生产状态账本。
- 百度公开页无需本程序提供凭据；抖音权限未配置，不发送请求。第三方费用无回执记未知，模型调用目前为0。
- 保留开发前所有未提交修改。未改变既有集素材及制作门禁。

## 来源与配置

配置：`production/00_项目配置/热门词条雷达配置.json`。没有配置时默认全部来源未启用，避免测试/新环境隐式联网。当前项目显式启用百度公开热榜。抖音仍 NOT_CONFIGURED。

百度适配器只访问固定 HTTPS 公开榜单，15秒超时，最多4MB响应，每30分钟最多一次尝试，失败也消耗间隔；不绕过验证码。解析 s-data 中 hotList/realtime 卡片；word 保留原词、hotScore 保留字符串。index 不能直接当真实榜名次，统一显示列表位置，置顶独立标识。updateTime 保留原值并按Unix秒转UTC；未提供时不补当前时间。榜单内容最多保存50条观测，完整响应保存，截断明确标记。

来源规则核对：[百度规则](https://top.baidu.com/board?page=rule&tab=realtime) 与 [实际榜单](https://top.baidu.com/board?tab=realtime)。平台热搜指数不是精确搜索量；程序的30分钟间隔为项目降耗参数。

缓存不更新时间；源时间与观测时间分别保存。3小时热榜时效按两种时间检查，源时间未知单独显示；时钟回退隔离。相同 operation-id 返回原报告；中断请求标 IN_PROGRESS 并保留恢复位置，不悄悄再次请求。新请求相同源时间不会生成“上涨”结论。来源失败保留旧观测的实际年龄。

## 手工JSON契约

```json
{
  "source_id": "manual_baidu",
  "source_family_id": "baidu",
  "platform": "百度",
  "signal_type": "hot_list",
  "source_url": "https://top.baidu.com/board?tab=realtime",
  "fetched_at": "2026-11-03T16:00:00+08:00",
  "source_updated_at": null,
  "raw": {"items": [{"title": "此处替换真实原词", "heat": "123"}]},
  "items": [{
    "term": "此处替换真实原词",
    "term_pointer": "/items/0/title",
    "raw_value": "123",
    "metric_pointer": "/items/0/heat",
    "metric_name": "热搜指数",
    "unit": "平台指数"
  }]
}
```

以上仅契约示意，不能直接导入生产当成实时热词。没有数据时显式 items:[] 与 allow_empty:true；失败不是有效空结果。数字缺失不填0；null、缺失、合法零分开保存。若有真实排名，提供 rank 与 rank_pointer。每个有值字段须精确映射原文。构造样本不能走生产CLI；单元测试仅用临时目录。

手工来源即使字段映射通过，仍为热度未知，不能自行指定 _trusted_adapter 变成已观测热门。截图/OCR须先人工核对并整理原文和定位；本实现不会自动宣布OCR或人工核验通过。

旧快照桥接保持 manual_lead，旧库缺来源URL时明确缺失，不伪造出处或热度。

## 词条与审核

原词、ENTITY、EXPANSION、TOPIC 分开；另支持 EVERGREEN、CUSTOM、ANNIVERSARY。

```json
{
  "term_kind": "ENTITY",
  "term": "文物",
  "derived_from_observation_id": "OBS-...",
  "extraction_pointer": "/data/cards/0/content/3/word"
}
```

ENTITY 必须引用具体观测和包含该词的原文位置。实体无独立热度；父观测过期则语境过期。EXPANSION 即使有父词仍标扩展。TOPIC 必须提供 topic_id、topic_url、platform，仍为待核；加井号不能创建真实话题证据。

初始分类仅给标题关键词提示，身份均待消歧。审核JSON含 keyword_id、inspect返回的 input_hash、executor、method（human/model）、evidence 和 classification。classification 包含 object_type、historical_relevance、context数组、identity_status。确认实体需真实 human 记录及 entity（standard_name、object_type、era_region、sources，每个来源含url和locator）。程序只校验记录完整性，不能保证提交者确实执行人工核查。模型不能自行将身份升级 VERIFIED_ENTITY。每次审核保留前版和哈希；同名词/别名不会自动合并。未实现实体合并操作，避免不可撤销误并。

## 输出与审计

工作区权威：`production/01_选题库/热门词条库/state.json`。

桌面可读视图使用已配置 output_dir 下 `01_选题库/热门词条库`，包含词条总览.md、总表CSV/JSON、收藏、不可变按次报告和导入说明。CSV防公式注入，JSON保持原词。导出失败不回滚已保存权威；重新 show 可恢复视图。桌面不是第二个状态库。

原始数据按内容哈希保存，不自动清理。报告读取时检查原文存在与哈希，丢失则撤销热门展示。请求响应、来源覆盖、限额、错误、请求数、缓存数和模型调用数按run保存。未发送请求不造快照；HTTP错误响应保留；无响应记录absence_reason。

## 验收边界

确定性反例测试与真实来源试运行分别记录到 `docs/keyword-radar-acceptance.json`。测试样本不是人工金标准或真实三时点证据。

尚需真实外部验收：至少3个不同有效观测时点、逐字段人工核验；60个有依据的分类案例（30开发/30锁定、按实体事件隔离），真实人工真值与分子分母统计。没有这些证据不宣称分类准确率90%或K3/K5全部验收完成。

inspect 展示真实观测历史。仅来源、精确词、地区、语言、设备、指标单位、窗口长度、聚合方法和解析版本完整且一致，并有不同源更新时间时才计算指标变化；零基数增长率N/A，排名变化单列。百度页面缺窗口等可比信息时不计算增长，不作7/30日外推或跨平台分数。V3显式选词研究已接入，见 topic-discovery-v3.md；单集推广匹配和平台发布未启用。自动模型分类、复杂消歧、实体合并拆分、来源扩展属于后续质量迭代；当前可用显式审核处理分类。

CSV元数据沿用JSON来源/时间字段，并提供 columns: {"term":"原词列","raw_value":"指标列"}、metric_name、unit；不猜列名或采集时间。CSV空指标保持原字符串，无法解析时数值为null。
