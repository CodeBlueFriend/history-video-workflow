import argparse
import json
import sys
import subprocess
from pathlib import Path
from .core import Episode, WorkflowError, default_root, desktop, exclusive, initialize, new_episode, read, validate_caps, write
from .guidance import startup_guide, startup_text


def parser():
    p = argparse.ArgumentParser(description='历史长视频 V8 本地工作台；外部创作、审核与剪辑采用显式文件交接',
                                epilog=startup_text(), formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--root', type=Path, help='项目运行目录；默认当前程序工作区下 production')
    sub = p.add_subparsers(dest='command')
    q = sub.add_parser('start', help='V8裸启动选方向，明确方向后直接选题；不调用雷达')
    q.add_argument('--mode', choices=['direct_topic','keyword_to_story'])
    q.add_argument('--direction', choices=['1','2','HISTORICAL_FIGURE','FOLK_CASE_STORY'])
    q.add_argument('--subtype', choices=['CASE','FOLK_STORY'])
    q = sub.add_parser('direct-topic', help='直接选题，明确不调用热榜')
    q.add_argument('--direction', choices=['1','2','HISTORICAL_FIGURE','FOLK_CASE_STORY'])
    q.add_argument('--subtype', choices=['CASE','FOLK_STORY'])
    q = sub.add_parser('keyword-stories', help='热词找故事：先看合格词卡，等待选词')
    q.add_argument('--direction', choices=['1','2','HISTORICAL_FIGURE','FOLK_CASE_STORY'])
    q.add_argument('--subtype', choices=['CASE','FOLK_STORY'])
    q = sub.add_parser('run-until-blocked'); q.add_argument('--episode'); q.add_argument('--max-steps', type=int, default=12)
    q = sub.add_parser('library-import'); q.add_argument('folder', type=Path)
    for name in ('library-record', 'replenish', 'replenish-import', 'sweep-run', 'playback-metric', 'playback-import', 'playback-plan', 'playback-correct'):
        q=sub.add_parser(name); q.add_argument('file',type=Path)
    for name in ('library-query','case-query','inventory'):
        q=sub.add_parser(name); q.add_argument('query',nargs='?',default=''); q.add_argument('--direction'); q.add_argument('--subtype')
    sub.add_parser('playback-report')
    sub.add_parser('v8-migrate')
    for name in ('timing-calibrate','timing-use','timing-policy','audio-settings','paragraph-evidence','chapter-budget','playback-register'):
        q=sub.add_parser(name); q.add_argument('episode'); q.add_argument('file',type=Path)
    q=sub.add_parser('writer-task'); q.add_argument('episode')
    q=sub.add_parser('script-check', help='只读定位口播复述、编辑说明、章节和证据疑点')
    q.add_argument('episode')
    q=sub.add_parser('continue-episode', help='执行当前或指定集到真实等待'); q.add_argument('episode',nargs='?')
    q = sub.add_parser('research-start', help='明确选择卡片或指定历史词，只建研究会话'); q.add_argument('file', type=Path)
    q = sub.add_parser('research-show', help='恢复明确研究会话'); q.add_argument('session')
    q = sub.add_parser('research-import', help='导入真实故事研究卡与请求回执'); q.add_argument('session'); q.add_argument('file', type=Path)
    q = sub.add_parser('research-batch', help='至少3条合格研究故事转正式待选批次'); q.add_argument('session'); q.add_argument('batch')
    for name in ('next', 'audio-arrived'):
        q = sub.add_parser(name); q.add_argument('episode', nargs='?')
        if name == 'audio-arrived': q.add_argument('--file', type=Path, help='音频版本与任务映射 JSON')
    for name in ('activate', 'ensure-layout', 'audio-accept', 'visual-tasks', 'reconcile', 'delivery-check'):
        q = sub.add_parser(name); q.add_argument('episode')
    for name in ('render-profile', 'render-start', 'render-abort'):
        q = sub.add_parser(name, help={'render-profile':'导入短样片验收并冻结本集最终输出规格',
                                      'render-start':'领取一次绑定冻结规格的全片渲染执行权',
                                      'render-abort':'登记全片渲染失败/取消回执'}[name])
        q.add_argument('episode'); q.add_argument('file', type=Path)
    for name in ('job-create', 'job-import', 'job-start', 'quality-evidence', 'legacy-adopt'):
        q = sub.add_parser(name); q.add_argument('episode'); q.add_argument('file', type=Path)
    sub.add_parser('startup-guide', help='单独阅读素材检索、故事筛选与选题建议；无需初始化')
    init = sub.add_parser('init', help='在工作区初始化项目；桌面仅输出生产资料')
    init.add_argument('--output-dir', type=Path, help='生产资料输出目录，默认实际桌面/历史故事长篇')
    hot = sub.add_parser('hotspots', help='打开热点选题中心；后续参数转交独立模块')
    hot.add_argument('hotspot_args', nargs=argparse.REMAINDER)
    radar = sub.add_parser('radar', help='公共热门词条库；不采用到选题或发布')
    radar_sub = radar.add_subparsers(dest='radar_command', required=True)
    q = radar_sub.add_parser('refresh'); q.add_argument('--operation-id')
    q = radar_sub.add_parser('show'); q.add_argument('--object-type'); q.add_argument('--report-id')
    for name in ('import', 'add', 'review', 'account-review', 'source-review'):
        q = radar_sub.add_parser(name); q.add_argument('file', type=Path)
    q = radar_sub.add_parser('import-csv'); q.add_argument('file', type=Path); q.add_argument('--metadata', type=Path, required=True)
    q = radar_sub.add_parser('import-hotspot'); q.add_argument('snapshot_id')
    q = radar_sub.add_parser('inspect'); q.add_argument('keyword_id')
    q = radar_sub.add_parser('favorite'); q.add_argument('--report-id', required=True)
    choice = q.add_mutually_exclusive_group(required=True)
    choice.add_argument('--keyword-id'); choice.add_argument('--index', type=int)
    q.add_argument('--remove', action='store_true'); q.add_argument('--reason', default='')
    sub.add_parser('list', help='列出本集状态')
    sub.add_parser('story-history', help='查看已立项及补录的故事线历史；允许人物重复')
    for name in ('story-record', 'story-check'):
        q = sub.add_parser(name, help='补录已有故事历史' if name == 'story-record' else '检查故事线是否重复')
        q.add_argument('file', type=Path)
    q = sub.add_parser('story-profile', help='为旧项目补录或修改故事线档案')
    q.add_argument('episode'); q.add_argument('file', type=Path); q.add_argument('--reopen-reason')
    q = sub.add_parser('topic-options', help='导入3—10个候选选题，等待用户选择')
    q.add_argument('file', type=Path)
    q = sub.add_parser('topic-list', help='查看指定批次候选选题')
    q.add_argument('batch')
    q = sub.add_parser('topic-select', help='选择候选立项；省略候选编号时交互选择并补充想法')
    q.add_argument('batch'); q.add_argument('candidate', nargs='?'); q.add_argument('--idea', default='')
    q.add_argument('--minimum', type=float); q.add_argument('--maximum', type=float)
    q.add_argument('--sample', action='store_true', help='样片/测试项目，不计故事历史或占用')
    q = sub.add_parser('idea', help='从UTF-8文本追加个人想法，失效旧审核与下游产物')
    q.add_argument('episode'); q.add_argument('file', type=Path); q.add_argument('--reopen-reason')

    n = sub.add_parser('new', help='复制模板创建新集')
    n.add_argument('title'); n.add_argument('--minimum', type=float); n.add_argument('--maximum', type=float)
    n.add_argument('--story-file', required=True, type=Path, help='故事线JSON档案，用于重复检查')
    n.add_argument('--sample', action='store_true', help='样片/测试项目，不计故事历史或占用')
    for name in ('capabilities', 'topic', 'public-source'):
        q = sub.add_parser(name); q.add_argument('file', type=Path)
    for name in ('status', 'check', 'lock', 'handoff', 'deliver', 'preflight', 'run-start', 'cover-status', 'publication-check', 'article-check', 'article-packet', 'image-requirements'):
        q = sub.add_parser(name); q.add_argument('episode')
    q = sub.add_parser('player-profile', help='选择新增播放器剪辑版本；不生成视觉素材')
    q.add_argument('episode'); q.add_argument('--reason', required=True)
    q = sub.add_parser('player-package', help='音频与五套封面验收后生成豆包/剪映交接素材；不剪辑')
    q.add_argument('episode'); q.add_argument('--font-file', required=True, type=Path)
    q = sub.add_parser('cover-plan', help='查看本集封面快照；--refresh显式采用当前默认规格并保留历史')
    q.add_argument('episode'); q.add_argument('--refresh', action='store_true')
    q = sub.add_parser('trends-import', help='归档每周10平台热点检索快照，逐项保留失败')
    q.add_argument('file', type=Path)
    q = sub.add_parser('tag-match', help='按锁稿、长期定位和本地热点快照分析各平台标签')
    q.add_argument('episode')
    q = sub.add_parser('publication-package', help='生成各平台本地发布文案包；标题与视频一致，不执行发布')
    q.add_argument('episode'); q.add_argument('--file', type=Path, help='导入编辑后的文案JSON；省略时复用文案或建立待填写草稿')
    q.add_argument('--draft', action='store_true', help='准备未锁稿的发布资料；明确标记审核待完成，不改变锁稿或验收状态')
    q = sub.add_parser('article-package', help='今日头条文字版专项改写与排版；无输入时建立任务，未执行上传')
    q.add_argument('episode'); q.add_argument('--file', type=Path)
    q = sub.add_parser('run-finish', help='总结本次制作耗时和有回执的实际算力用量；排除手动配音')
    q.add_argument('episode'); q.add_argument('file', type=Path)
    q = sub.add_parser('run-stage', help='记录制作阶段活动/等待；不代表CPU/GPU算力')
    q.add_argument('episode'); q.add_argument('stage', choices=['research','writing','audio_review','image_generation','image_review','uploads','timeline','render','quality_review','delivery'])
    q.add_argument('action', choices=['start','pause','resume','finish']); q.add_argument('--note', default='')
    q = sub.add_parser('content', help='导入资料、提纲或文稿；不自动生成历史事实')
    q.add_argument('episode'); q.add_argument('kind', choices=['source','claim','claim-archive','timeline','disputes','outline','script']); q.add_argument('file', type=Path); q.add_argument('--reopen-reason')
    q = sub.add_parser('stage-packet', help='写稿前的资料/提纲独立审核包')
    q.add_argument('episode'); q.add_argument('role', choices=['evidence','outline'])
    q = sub.add_parser('stage-review', help='导入真实前置审核记录')
    q.add_argument('episode'); q.add_argument('file', type=Path)
    q = sub.add_parser('review-packet', help='只提供事实、目标稿与量表的独立审核输入')
    q.add_argument('episode'); q.add_argument('role')
    for name in ('review','resolve','timing','audio-package','receive-audio','asset','verify-asset','plan','export','accept'):
        q = sub.add_parser(name); q.add_argument('episode'); q.add_argument('file', type=Path)
    q = sub.add_parser('minimax-package', help='从口播稿生成独立MiniMax版本，保留历史；不调用配音')
    q.add_argument('episode'); q.add_argument('--file', type=Path, help='按原稿哈希绑定的分段语气计划')
    q = sub.add_parser('minimax-plan', help='绑定经试听及模型、网页支持核验的语义标记计划')
    q.add_argument('episode'); q.add_argument('file', type=Path)
    q = sub.add_parser('minimax-upgrade', help='显式升级本集配音规则并重新核验音频与时长')
    q.add_argument('episode'); q.add_argument('file', type=Path)
    q = sub.add_parser('minimax-check', help='检查MiniMax稿是否对应当前原稿')
    q.add_argument('episode')
    q = sub.add_parser('timing-full-audio', help='锁稿前仅以完整解码音轨实测时长；正文对应和听审保持待核')
    q.add_argument('episode'); q.add_argument('file', type=Path)
    q = sub.add_parser('audio-human-review', help='用户已完成人工全轨审核时登记对应与听审，不要求ASR')
    q.add_argument('episode'); q.add_argument('--asset', default='A001'); q.add_argument('--declaration', required=True)
    q = sub.add_parser('document'); q.add_argument('episode'); q.add_argument('stage', choices=['PLAN','TIMED'])
    return p


def main(argv=None):
    command_parser = parser()
    args = command_parser.parse_args(argv)
    try:
        root = args.root.expanduser().resolve() if args.root else default_root()
        cmd = args.command or 'start'
        if cmd != 'startup-guide':
            print(startup_text(), file=sys.stderr)
        if cmd == 'startup-guide':
            result = startup_guide()
        elif cmd in ('start', 'direct-topic', 'keyword-stories'):
            from .coordinator import start
            if not (root / '00_项目配置/工作台配置.json').exists():
                initialize(root, desktop() / '历史故事长篇')
            with exclusive(root):
                result = start(root, 'direct_topic' if cmd=='direct-topic' else 'keyword_to_story' if cmd=='keyword-stories' else getattr(args, 'mode', None), getattr(args, 'direction', None), getattr(args, 'subtype', None))
        elif cmd in ('continue-episode', 'run-until-blocked'):
            from .coordinator import resolve_episode
            from .runner import run
            ep = resolve_episode(root, getattr(args, 'episode', None))
            result = run(root, ep.s['episode'], getattr(args, 'max_steps', 12))
        elif cmd == 'v8-migrate':
            from .migration import upgrade
            with exclusive(root): result=upgrade(root)
        elif cmd in ('library-query','case-query','inventory'):
            from .library import query, inventory
            result = inventory(root,args.direction,args.subtype) if cmd=='inventory' else query(root,'case' if cmd=='case-query' else None,args.query)
        elif cmd == 'sweep-run':
            from .library import sweep_run
            result=sweep_run(root,read(args.file))
        elif cmd in ('library-import','library-record','replenish','replenish-import'):
            from .library import import_bundle, import_record, replenish, replenish_import
            with exclusive(root):
                if cmd=='library-import': result=import_bundle(root,args.folder)
                else: result={'library-record':import_record,'replenish':replenish,'replenish-import':replenish_import}[cmd](root,read(args.file))
        elif cmd in ('playback-metric','playback-import','playback-plan','playback-correct','playback-report'):
            from .playback import metric, import_csv, report, plan, correct
            if cmd=='playback-report': result=report(root)
            else:
                with exclusive(root): result=import_csv(root,args.file) if cmd=='playback-import' else {'playback-metric':metric,'playback-plan':plan,'playback-correct':correct}[cmd](root,read(args.file))
        elif cmd in ('research-start', 'research-show', 'research-import', 'research-batch'):
            from .discovery import begin_research, research_path, import_research, create_batch
            if cmd == 'research-batch':
                result = create_batch(root, args.session, args.batch)
            else:
                with exclusive(root):
                    if cmd == 'research-start': result = begin_research(root, read(args.file))
                    elif cmd == 'research-show': result = read(research_path(root, args.session))
                    else: result = import_research(root, args.session, read(args.file))
        elif cmd == 'next':
            from .coordinator import next_action
            result = next_action(root, args.episode)
        elif cmd == 'hotspots':
            from .hotspots import launch
            return launch(root, args.hotspot_args)
        elif cmd == 'radar':
            from . import keyword_radar as radar
            root.mkdir(parents=True, exist_ok=True)
            with exclusive(root):
                action = args.radar_command
                if action == 'refresh':
                    result = radar.refresh(root, args.operation_id)
                elif action == 'show':
                    result = radar.show(root, args.report_id, args.object_type)
                elif action == 'import':
                    result = radar.import_file(root, read(args.file))
                elif action == 'import-csv':
                    result = radar.import_csv(root, args.file, read(args.metadata))
                elif action == 'import-hotspot':
                    result = radar.import_hotspot(root, args.snapshot_id)
                elif action == 'add':
                    result = radar.add_term(root, read(args.file))
                elif action == 'review':
                    result = radar.review(root, read(args.file))
                elif action == 'source-review':
                    from .discovery import review_source
                    result = review_source(root, read(args.file))
                elif action == 'account-review':
                    from .discovery import review_card
                    result = review_card(root, read(args.file))
                elif action == 'inspect':
                    result = radar.inspect(root, args.keyword_id)
                elif action == 'favorite':
                    result = radar.favorite(root, args.report_id, args.keyword_id, args.index, not args.remove, args.reason)
                if 'rows' in result:
                    result = {k: v for k, v in result.items() if k not in ('rows', 'rejections')}
        elif cmd == 'init':
            result = initialize(root, args.output_dir or desktop() / '历史故事长篇')
        elif cmd == 'trends-import':
            from .tags import import_snapshot
            with exclusive(root):
                result = import_snapshot(root, read(args.file))
        elif cmd in ('story-history', 'story-record', 'story-check'):
            from .story_history import history, record, check
            result = history(root) if cmd == 'story-history' else (record(root, read(args.file)) if cmd == 'story-record' else check(root, read(args.file)))
        elif cmd in ('topic-options', 'topic-list', 'topic-select'):
            from .topics import save_options, batch_path, select
            from .core import require
            if cmd == 'topic-options':
                result = save_options(root, read(args.file))
            elif cmd == 'topic-list':
                result = read(batch_path(root, args.batch))
                from .story_history import check
                result['storyline_checks'] = {o['id']: check(root, o['story']) if o.get('story') else {'status': 'MISSING_PROFILE'} for o in result['options']}
            else:
                if args.candidate is None:
                    require(sys.stdin.isatty(), '非交互调用请提供候选编号；先用 topic-list 查看选项')
                    data = read(batch_path(root, args.batch))
                    for option in data['options']:
                        print(f"{option['id']}: {option['title']}\n  {option['summary']}\n  角度：{option['angle']}", file=sys.stderr)
                    args.candidate = input('请输入候选编号：').strip()
                    extra = input('补充你的想法（可留空，后续可用 idea 追加）：').strip()
                    args.idea = '\n'.join(x for x in (args.idea, extra) if x)
                result = select(root, args.batch, args.candidate, args.idea, args.minimum, args.maximum,
                                production_kind='SAMPLE' if args.sample else None)
        elif cmd == 'new':
            result = new_episode(root, args.title, args.minimum, args.maximum, story=read(args.story_file),
                                 production_kind='SAMPLE' if args.sample else 'FORMAL')
        elif cmd == 'list':
            result = [read(p) for p in root.glob('EP*/00_项目记录/工作台状态.json')]
            from .workflow import derive, project_status
            result = [{'episode': s['episode'], 'revision': s['revision'], 'legacy_recorded_status': s['status'],
                       'status': project_status(Episode(root, s['episode'])), 'next_action': derive(Episode(root, s['episode']))} for s in result]
        elif cmd in ('capabilities','topic','public-source'):
            data = read(args.file)
            with exclusive(root):
                if cmd == 'capabilities':
                    validate_caps(data)
                    path = root / '00_项目配置/已核验工具.json'
                    if path.exists():
                        from .core import digest
                        write(root / f'00_项目配置/工具历史/{digest(read(path))}.json', read(path))
                    write(path, data)
                else:
                    from .core import require
                    require(data.get('id') and data.get('title'), '记录需要 id 和 title')
                    path = root / ('01_选题库/工作台选题库.json' if cmd=='topic' else '02_公共素材库/工作台来源索引.json')
                    items = read(path) if path.exists() else []
                    items.append(data); write(path, items)
                result = {'saved': str(path)}
        else:
            with exclusive(root):
                from .coordinator import resolve_episode
                episode = resolve_episode(root, args.episode)
                from .budget import save_preflight, start_run, finish_run
                if episode.s.get('script') and cmd in ('lock', 'audio-package', 'receive-audio', 'asset', 'plan', 'export', 'render-profile', 'render-start'):
                    preview = save_preflight(episode)
                    print(json.dumps({'startup_preflight': preview}, ensure_ascii=False), file=sys.stderr)
                if cmd in ('timing-calibrate','timing-use','timing-policy','audio-settings','paragraph-evidence','chapter-budget','playback-register'):
                    from .timing import calibrate, use_profile, set_policy, audio_settings
                    from .narration import import_map, chapters
                    from .playback import register
                    result={'timing-calibrate':calibrate,'timing-use':use_profile,'timing-policy':set_policy,'audio-settings':audio_settings,'paragraph-evidence':import_map,'chapter-budget':chapters,'playback-register':register}[cmd](episode,read(args.file))
                elif cmd == 'script-check':
                    from .editorial import report
                    result = report(episode)
                elif cmd == 'writer-task':
                    from .narration import writer_packet
                    result=writer_packet(episode)
                elif cmd == 'activate':
                    from .coordinator import activate
                    activate(root, episode.s['episode'])
                    result = {'active_episode_id': episode.s['episode']}
                elif cmd == 'ensure-layout':
                    from .layout import ensure_episode_layout
                    result = ensure_episode_layout(episode)
                elif cmd == 'reconcile':
                    from .reconciliation import reconcile
                    result = reconcile(episode)
                elif cmd == 'audio-arrived':
                    from .intake import audio_arrived
                    result = audio_arrived(episode, read(args.file) if args.file else None)
                elif cmd == 'audio-accept':
                    from .intake import accept_audio
                    result = accept_audio(episode)
                elif cmd == 'player-profile':
                    from .player import select
                    result = select(episode, args.reason)
                elif cmd == 'player-package':
                    from .player import package
                    result = package(episode, args.font_file)
                elif cmd == 'visual-tasks':
                    from .jobs import visual_tasks
                    result = visual_tasks(episode)
                elif cmd == 'legacy-adopt':
                    from .reconciliation import adopt
                    result = adopt(episode, read(args.file))
                elif cmd == 'job-start':
                    from .jobs import start_job
                    result = start_job(episode, read(args.file))
                elif cmd == 'render-profile':
                    from .rendering import set_profile
                    result = set_profile(episode, read(args.file))
                elif cmd == 'render-start':
                    from .rendering import start
                    result = start(episode, read(args.file))
                elif cmd == 'render-abort':
                    from .rendering import abort
                    result = abort(episode, read(args.file))
                elif cmd in ('job-create', 'job-import'):
                    from .jobs import enqueue, register
                    result = (enqueue if cmd == 'job-create' else register)(episode, read(args.file))
                elif cmd == 'quality-evidence':
                    from .quality import register
                    result = register(episode, read(args.file))
                elif cmd == 'delivery-check':
                    from .delivery import readiness
                    result = readiness(episode)
                elif cmd == 'preflight':
                    result = save_preflight(episode)
                elif cmd == 'run-start':
                    result = start_run(episode)
                elif cmd == 'run-stage':
                    from .budget import stage_event
                    result = stage_event(episode, {'stage':args.stage,'action':args.action,'note':args.note})
                elif cmd == 'run-finish':
                    result = finish_run(episode, read(args.file))
                elif cmd == 'minimax-package':
                    from .minimax import package
                    result = package(episode, read(args.file) if args.file else None)
                elif cmd == 'minimax-check':
                    from .minimax import check
                    result = check(episode)
                elif cmd == 'timing-full-audio':
                    from .timing import register_full_audio_measurement, measure_estimate
                    receipt = register_full_audio_measurement(episode, args.file)
                    result = {'measurement': receipt, 'timing': measure_estimate(episode)}
                elif cmd == 'minimax-plan':
                    from .minimax import set_plan
                    result = set_plan(episode, read(args.file))
                elif cmd == 'minimax-upgrade':
                    from .minimax import upgrade_pacing
                    result = upgrade_pacing(episode, read(args.file))
                elif cmd == 'audio-human-review':
                    from .intake import human_review_audio
                    result = human_review_audio(episode, {
                        'asset_id': args.asset, 'confirmed_by_user': True,
                        'scope': 'FULL', 'speed': 1.0, 'declaration': args.declaration})
                elif cmd == 'status':
                    from .workflow import derive, project_status
                    result = {**episode.s, 'legacy_recorded_status': episode.s['status'], 'status': project_status(episode), 'next_action': derive(episode)}
                elif cmd == 'cover-plan':
                    from .covers import config as cover_config, refresh_plan
                    result = refresh_plan(episode) if args.refresh else episode.s.get('cover_plan') or cover_config(root)
                elif cmd == 'image-requirements':
                    from .visuals import report
                    result = report(episode.s)
                elif cmd == 'cover-status':
                    from .covers import delivery_status
                    from .workflow import covers_ready
                    result = covers_ready(episode)
                elif cmd == 'tag-match':
                    from .publishing import build
                    result = build(episode)['tag_analysis']
                elif cmd == 'publication-package':
                    from .publishing import save_package
                    result = save_package(episode, read(args.file) if args.file else None, draft=args.draft)
                elif cmd == 'article-package':
                    from .articles import save_article
                    result = save_article(episode, read(args.file) if args.file else None)
                elif cmd == 'article-check':
                    from .articles import check_article
                    result = check_article(episode)
                elif cmd == 'article-packet':
                    from .articles import packet
                    result = packet(episode)
                elif cmd == 'publication-check':
                    from .publishing import check_package
                    result = check_package(episode)
                elif cmd == 'check':
                    from .workflow import derive, project_status
                    result = {'lock_blockers': episode.blockers(), 'next_action': derive(episode), 'status': project_status(episode), 'integrations': read(root/'00_项目配置/工作台配置.json')['integrations']}
                elif cmd == 'story-profile':
                    from .story_history import set_profile
                    result = set_profile(episode, read(args.file), args.reopen_reason)
                elif cmd == 'idea':
                    from .topics import add_idea
                    result = add_idea(episode, args.file.read_text(encoding='utf-8'), args.reopen_reason)
                elif cmd == 'content':
                    data = args.file.read_text(encoding='utf-8') if args.kind=='outline' else read(args.file)
                    result = episode.content(args.kind, data, args.reopen_reason)
                    if args.kind == 'script':
                        from .editorial import enabled
                        if enabled(episode.s):
                            from .story_signals import analyze
                            result['editor_hints'] = analyze(episode.s['script']['paragraphs'])
                        try:
                            result['preflight'] = save_preflight(episode)
                        except WorkflowError as error:
                            result['preflight_pending'] = str(error)
                        from .minimax import config, package
                        if config(root)['enabled']:
                            result['minimax'] = package(episode)
                elif cmd == 'stage-packet':
                    result = episode.stage_packet(args.role)
                elif cmd == 'stage-review':
                    result = episode.stage_review(read(args.file))
                elif cmd == 'review-packet':
                    result = episode.review_packet(args.role)
                elif cmd == 'document':
                    result = episode.document(args.stage)
                elif cmd in ('lock','handoff','deliver'):
                    result = getattr(episode, cmd)()
                else:
                    method = {'verify-asset':'verify_asset','audio-package':'audio_package','receive-audio':'receive_audio','plan':'set_plan','export':'register_export'}.get(cmd, cmd)
                    result = getattr(episode, method)(read(args.file))
                if cmd in ('lock', 'audio-package', 'receive-audio', 'asset', 'verify-asset', 'audio-human-review', 'document', 'handoff', 'export', 'accept') and read(root/'00_项目配置/工作台配置.json').get('output_dir'):
                    try:
                        result['delivery'] = episode.deliver()
                    except (WorkflowError, OSError) as error:
                        result['delivery_error'] = str(error)
                        result['recovery'] = '工作区操作已保存；排除输出问题后运行 deliver 重试'
        if cmd in ('start','direct-topic') and result.get('candidate_count',0)>=3:
            from .topics import save_options
            batch={'id':result['session_id']+'-batch','session_id':result['session_id'],'story_direction':result['story_direction'],'story_subtype':result.get('story_subtype'),'options':result['candidate_preview']}
            result['batch']=save_options(root,batch)
            result['phase']='AWAITING_TOPIC_SELECTION'
        if cmd == 'topic-select' and result.get('episode'):
            from .runner import run
            result['continuation'] = run(root, result['episode'])
        if cmd in ('audio-arrived','audio-accept','job-import'):
            from .runner import run
            result['continuation'] = run(root, episode.s['episode'])
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (WorkflowError, OSError, ValueError, KeyError, TypeError, ImportError, subprocess.CalledProcessError, EOFError) as e:
        print(json.dumps({'error': str(e), 'status': 'BLOCKED'}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
