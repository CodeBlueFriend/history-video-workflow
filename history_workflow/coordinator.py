"""Thin local orchestration. Research and human reviews are never simulated."""
import uuid
from .core import Episode, read, write, require, now
from .guidance import startup_guide
from .story_history import history


def session_path(root):
    return root / '00_项目配置/流程会话.json'


def sessions(root):
    p = session_path(root)
    return read(p) if p.exists() else {'schema': 6, 'active_episode_id': None, 'sessions': []}


def activate(root, name, preserve_topic_session=False):
    Episode(root, name)
    data = sessions(root)
    data['active_episode_id'] = name
    if not preserve_topic_session:
        data['current_session_id'] = None
    write(session_path(root), data)


def resolve_episode(root, name=None):
    selected = name or sessions(root)['active_episode_id']
    require(selected, '当前集未明确；请提供集名或运行 activate，不按最新编号猜测')
    return Episode(root, selected)


def start(root, mode=None, direction=None, subtype=None):
    from .directions import enabled, normalize, validate, menu
    direction = normalize(direction)
    if enabled(root) and mode is None and direction is None:
        data=sessions(root);task={**menu(),'session_id':'start-'+uuid.uuid4().hex[:12],'episode_id':None,'created_at':now()}
        data['sessions'].append(task);data['current_session_id']=task['session_id'];write(session_path(root),data)
        return task
    if enabled(root):
        if not direction and mode=='keyword_to_story':
            context=sessions(root);current=next((x for x in context['sessions'] if x.get('session_id')==context.get('current_session_id')), {})
            direction=current.get('story_direction');subtype=subtype or current.get('story_subtype')
        direction = direction or 'HISTORICAL_FIGURE'
        validate(direction, subtype)
    from .discovery import config, browse_keywords
    chosen = mode or config(root)['default_mode']
    require(chosen in ('direct_topic', 'keyword_to_story'), '未知选题模式')
    if chosen == 'keyword_to_story':
        result = browse_keywords(root)
        result.update(story_direction=direction, story_subtype=subtype)
        return result
    data = sessions(root)
    ident = 'start-' + uuid.uuid4().hex[:12]
    prefs = root / '00_项目配置/内容选题偏好.json'
    task = {'session_id': ident, 'phase': 'TOPIC_DISCOVERY', 'created_at': now(),
            'origin_mode': 'direct_topic', 'radar_called': False,
            'startup_guide': startup_guide(), 'preferences': read(prefs) if prefs.exists() else {},
            'story_history': history(root), 'action_type': 'RESEARCH_TOPIC_OPTIONS',
            'actor': 'Codex', 'minimum_candidates': 3, 'budget': None,
            'required_fields': ['id', 'title', 'summary', 'angle', 'celebrity_relation', 'suspense', 'sources_boundary', 'fiction_boundary', 'duration_seconds', 'story'],
            'completion_condition': '实际研究后用 topic-options 导入至少3个未重复候选，并向用户展示，等待选择；本任务包不是候选',
            'batch_id': None, 'episode_id': None}
    if enabled(root):
        task.update(story_direction=direction, story_subtype=subtype)
        task['required_fields'] += ['story_direction', 'story_subtype', 'capacity_evidence', 'evidence_gaps']
        from .library import inventory
        stocks = inventory(root, direction, subtype)
        options = [r['data']['candidate'] for r in stocks['rows'] if r['current_status']=='READY'][:5]
        cfgpath=root/'00_项目配置/持续供题配置.json'
        if cfgpath.exists():
            cfg=read(cfgpath); frequency=cfg.get('weekly_case_publications')
            if direction=='FOLK_CASE_STORY' and frequency and cfg.get('auto_replenish') and stocks['ready_count']<4*frequency:
                from .library import replenish
                task['replenishment']=replenish(root,{'scope':direction+':'+str(subtype or 'MIXED'),'budget':cfg.get('request_budget',8)})
        task.update(candidate_preview=options, candidate_count=len(options), gap=max(0,3-len(options)), inventory_ready=stocks['ready_count'])
        if len(options)>=3:
            task['phase']='READY_TO_SAVE_BATCH'
        else:
            task['stop_reason']='当前已核库存不足；需实际补查，不用未核线索凑数'
    data['sessions'].append(task)
    data['current_session_id'] = ident
    write(session_path(root), data)
    return task


def bind_batch(root, batch):
    data = sessions(root)
    if batch.get('research_session_id'):
        from .discovery import research_path, save_research
        research = read(research_path(root, batch['research_session_id']))
        if batch['id'] not in research['batch_ids']:
            research['batch_ids'].append(batch['id'])
        research['status'] = 'AWAITING_STORY_SELECTION'
        save_research(root, research)
        return
    ident = batch.get('session_id') or data.get('current_session_id')
    if ident:
        target = next((s for s in data['sessions'] if s['session_id'] == ident), None)
        require(target is not None, '未知启动会话')
        target.update(batch_id=batch['id'], phase='AWAITING_TOPIC_SELECTION')
        write(session_path(root), data)


def next_action(root, name=None):
    from .workflow import derive
    data = sessions(root)
    if name is None and data.get('current_session_id'):
        current = next(s for s in data['sessions'] if s['session_id'] == data['current_session_id'])
        if not current.get('episode_id'):
            return current
    episode = resolve_episode(root, name)
    if episode.s.get('timing_contract_version'):
        from .runner import action
        return action(episode)
    return derive(episode)
