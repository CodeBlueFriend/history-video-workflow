"""Candidate selection and user-authored creative briefs, separate from evidence."""
import copy
import re
from pathlib import Path
from .core import require, read, write, now, digest, exclusive, new_episode
from .story_history import profile, check, ensure_distinct


def batch_path(root, batch_id):
    require(isinstance(batch_id, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,64}', batch_id), '候选批次编号仅允许字母、数字、下划线、短横线')
    return root / '01_选题库/候选批次' / (batch_id + '.json')


def validate_options(data, minimum_count=3):
    require(data.get('production_kind', 'FORMAL') in ('FORMAL', 'SAMPLE'), 'production_kind须为FORMAL或SAMPLE')
    path = batch_path(Path('.'), data.get('id'))
    options = data.get('options')
    require(isinstance(options, list) and minimum_count <= len(options) <= 10, '请提供3—10个候选选题')
    ids = set()
    for option in options:
        require(isinstance(option, dict), '选题必须是对象')
        for key in ('id', 'title', 'summary', 'angle'):
            require(isinstance(option.get(key), str) and option[key].strip(), '选题缺少 ' + key)
        require(option['id'] not in ids, '候选编号重复')
        ids.add(option['id'])
        if data.get('production_kind', 'FORMAL') == 'FORMAL':
            fields = ('suspense', 'sources_boundary', 'fiction_boundary')
            if data.get('story_direction', 'HISTORICAL_FIGURE') == 'HISTORICAL_FIGURE': fields += ('celebrity_relation',)
            for key in fields:
                require(isinstance(option.get(key), str) and option[key].strip(), '选题缺少 ' + key)
            seconds = option.get('duration_seconds')
            require(isinstance(seconds, list) and len(seconds) == 2 and all(type(v) in (int, float) for v in seconds) and 900 <= seconds[0] <= seconds[1] <= 3600, '候选时长须在900—3600秒内')
        if data.get('story_direction'):
            from .directions import validate_candidate
            validate_candidate(option, data['story_direction'], data.get('story_subtype'))
        profile(option.get('story'))
    return path


def save_options(root, data):
    validate_options(data)
    path = batch_path(root, data.get('id'))
    options = data['options']
    with exclusive(root):
        from .discovery import validate_batch
        validate_batch(root, data)
        require(not path.exists(), '批次已存在；请用新编号保存修订，避免覆盖已选内容')
        prior, checks = [], {}
        for option in options:
            result = check(root, option['story'], extra_records=prior)
            if data.get('production_kind') != 'SAMPLE':
                ensure_distinct(result)
            checks[option['id']] = result
            prior.append({'id': option['id'], 'title': option['title'], 'story': option['story'], 'status': 'SAME_BATCH'})
        write(path, {**data, 'created_at': now(), 'status': 'AWAITING_USER_SELECTION', 'storyline_checks': checks})
        from .coordinator import bind_batch
        bind_batch(root, data)
    return {'saved': str(path), 'batch': data['id'], 'options': options}


def select(root, batch_id, candidate_id, idea='', minimum=None, maximum=None, production_kind=None):
    data = read(batch_path(root, batch_id))
    matches = [o for o in data['options'] if o['id'] == candidate_id]
    require(len(matches) == 1, '候选编号不存在')
    profile(matches[0].get('story'))
    require(isinstance(idea, str), '个人想法必须是文本')
    from .discovery import validate_batch
    validate_batch(root, data)
    selected = matches[0]
    direction = data.get('story_direction', 'HISTORICAL_FIGURE')
    from .directions import enabled
    if enabled(root): selected.setdefault('story_direction', direction)
    if selected.get('case_id'):
        from .library import query
        case = query(root, 'case', ident=selected['case_id'])
        require(case, '案件须先导入版本化案件库')
        selected['case_snapshot'] = case[0]
        for state_path in root.glob('EP*/00_项目记录/工作台状态.json'):
            state = read(state_path); prior = state.get('creative_brief', {})
            if state.get('production_kind') != 'SAMPLE' and prior.get('selected', {}).get('case_id') == selected['case_id']:
                require(prior.get('batch_id') == batch_id and prior.get('selected', {}).get('id') == candidate_id, '同案已立项；不能跨方向换名重复')
    wanted = [minimum if minimum is not None else selected.get('duration_seconds',[None,None])[0], maximum if maximum is not None else selected.get('duration_seconds',[None,None])[1]]
    if data.get('story_direction'):
        require(selected['duration_seconds'][0] <= wanted[0] <= wanted[1] <= selected['duration_seconds'][1], '目标超过已审容量，需补证或显式改档')
    brief = {'batch_id': batch_id, 'batch_hash': digest(data), 'selected': copy.deepcopy(matches[0]),
             'ideas': [{'text': idea.strip(), 'created_at': now()}] if idea.strip() else [],
             'instruction': '选题角度与用户想法是创作要求，不是史实证据；事实主张须单独核查。'}
    if data.get('research_session_id'):
        brief['keyword_research_origin'] = copy.deepcopy(data['keyword_research_origin'])
        brief['research_session_id'] = data['research_session_id']
        brief['research_revision'] = data['research_revision']
    # Recover a prior selection even if writing the session receipt was interrupted.
    for state_path in root.glob('EP*/00_项目记录/工作台状态.json'):
        state = read(state_path)
        prior = state.get('creative_brief', {})
        if prior.get('batch_id') == batch_id and prior.get('selected', {}).get('id') == candidate_id:
            from .core import Episode
            from .layout import ensure_episode_layout
            from .coordinator import activate
            activate(root, state['episode'])
            episode = Episode(root, state['episode'])
            result = {'episode': state['episode'], 'path': str(episode.path), 'reused': True}
            if read(root / '00_项目配置/工作台配置.json').get('output_dir'):
                result['layout'] = ensure_episode_layout(episode)
            from .discovery import record_selection
            record_selection(root, data, state['episode'])
            return result
    planned = matches[0].get('duration_seconds', [None, None])
    result = new_episode(root, matches[0]['title'], minimum if minimum is not None else planned[0],
                         maximum if maximum is not None else planned[1], brief=brief,
                         production_kind=production_kind or data.get('production_kind', 'FORMAL'))
    from .coordinator import sessions, session_path
    session = sessions(root)
    for item in session['sessions']:
        if item.get('batch_id') == batch_id:
            item.update(episode_id=result['episode'], phase='PROJECT_CREATED')
    write(session_path(root), session)
    from .discovery import record_selection
    record_selection(root, data, result['episode'])
    return result


def add_idea(episode, text, reason=None):
    require(isinstance(text, str) and text.strip(), '个人想法不能为空')
    episode.editable(reason)
    brief = episode.s.setdefault('creative_brief', {'selected': {'title': episode.s['title']}, 'ideas': [],
        'instruction': '用户想法是创作要求，不是史实证据。'})
    brief['ideas'].append({'text': text.strip(), 'created_at': now()})
    episode.invalidate('evidence')
    episode.s['stage_reviews'] = {}
    return episode.save('追加用户创作想法；重开理由：' + (reason or '未锁稿'))
