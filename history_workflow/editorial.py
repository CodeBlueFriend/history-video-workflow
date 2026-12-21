"""Story editing for new V8 episodes. Evidence can be checked, taste cannot."""
import re
import unicodedata
from . import core


def enabled(s):
    return bool(s.get('timing_contract_version') and
                s.get('writing_rules', {}).get('story_editor', {}).get('version') == 1)


def key(value):
    if not isinstance(value, str):
        return ''
    return ''.join(unicodedata.normalize('NFKC', value).casefold().split())


def independent(reviewer, author):
    core.require(key(reviewer) and key(reviewer) != key(author), '审核人须有姓名或标识，且应独立于作者')


def chapter_checks(data):
    seen = {k: set() for k in ('id', 'new_information', 'transition')}
    for row in data['chapters']:
        for field, values in seen.items():
            value = re.sub(r'[，。！？、；,.!?]+$', '', key(row[field]))
            core.require(value and value not in values, f'章节 {row["id"]} 的 {field} 为空或重复，请写出本章实际变化及后果')
            values.add(value)
        core.require(key(row['listener_knows']) and key(row['listener_knows']) != key(row['new_information']),
                '章节须区分已知与新增信息')
        core.require(isinstance(row['claims'], list), '章节主张须为数组')


def bindings(s, rows):
    """One forward map drives the reverse index. Do not make authors edit both."""
    chapters = (s.get('chapter_budget') or {}).get('chapters', [])
    order = [ch['id'] for ch in chapters]
    core.require(order, '缺少章节预算')
    reverse = {cid: [] for cid in s['claims']}
    covered = []
    greeting = s['narration_profile']['greeting']
    closing = s['writing_rules'].get('closing', {}).get('text')
    for para, row in zip(s['script']['paragraphs'], rows):
        pid, text = para['id'], para['text']
        core.require(all(isinstance(row[k], list) and len(row[k]) == len(set(row[k]))
                         for k in ('claims','sources')), pid + ' 主张和来源须为不重复的编号数组')
        if row['nature'] == 'GREETING_CLOSING':
            core.require(text == greeting or (text == closing and para == s['script']['paragraphs'][-1]),
                    pid + ' 仅独立问候或末尾致谢可免证据')
            core.require(not row['claims'] and not row['sources'], pid + ' 问候致谢不挂史实')
            continue
        chapter = row.get('chapter')
        core.require(chapter in order, pid + ' 缺少对应章节 chapter')
        if not covered or chapter != covered[-1]:
            covered.append(chapter)
        sources = set(row['sources'])
        allowed = set()
        for cid in row['claims']:
            claim_sources = set(s['claims'][cid]['sources'])
            core.require(sources & claim_sources, f'{pid} 与 {cid} 来源无交集')
            allowed.update(claim_sources)
            reverse[cid].append(pid)
        core.require(sources <= allowed, pid + ' 含与本段主张无关的来源')
        if (row['nature'] in ('ALLEGATION', 'INFERENCE', 'RECONSTRUCTION', 'LEGEND', 'JUDICIAL_OPINION')
                or any(s['claims'][cid]['reliability'] in ('LIMITED', 'DISPUTED') for cid in row['claims'])):
            notes = row['qualifications']
            core.require(key(notes) or isinstance(notes, list) and any(map(key, notes)), pid + ' 缺少事实边界说明')
    core.require(covered == order, '正文须按提纲顺序覆盖每章，实际为 ' + str(covered))
    for ch in chapters:
        used = {cid for r in rows if r.get('chapter') == ch['id'] for cid in r['claims']}
        core.require(used.intersection(ch['claims']), ch['id'] + ' 缺少本章计划主张，核对正文或调整提纲')
    return reverse


FOCUS = {
    'evidence': '区分当时记录、事后追述与推断。逐项核对人物、动作、对象和时间，找出不能直接讲成事实的部分。',
    'outline': '从听众已知出发，检查下一章为何发生、哪项新事实改变了局面。调换两章若毫无影响，指出缺失的关系。结局能回答标题到哪一步？',
    'fact': '查易混人物、代词和动作对象，倒读主客体。追踪说法首次出现和最后查实的段落，别把后来的发现提前坐实。',
    'narrative': '先独立读 first_read 文件，再看资料。用自己的话复述开头留下的疑问、改变局面的行动和结尾给出的答案。指出最可能失去兴趣的一处及取舍。',
    'oral': '只按听到的先后顺序读，指出最难跟上的一句，说明谁做了什么、何处易误听、如何保留或改说。不要把默读写成真实试听。',
    'coherence': '沿时间、人物和消息传递顺序反查。指出最容易把先后误认作因果的地方，核对转场前后谁已知道什么。',
    'clean': '找出混进口播的写作指令、考据流程、同义总结或承接套话。删去后若会丢失关键限定，说明为什么保留。'
}
ANCHORS = {
    'narrative': {'opening': '此刻谁遇到了什么难题，听众还想知道什么',
                  'turn': '哪次行动、发现或选择改变局面，哪里最易失去兴趣',
                  'payoff': '如何回应开场，哪些仍不能断言'},
    'oral': {'listen': '原句最容易听错什么，如何处理'},
    'fact': {'attribution': '谁对谁做了什么，对照主张及限定'},
    'coherence': {'link': '从哪件事到哪件事，信息何时可知'},
    'clean': {'edit': '具体删改或保留理由'}
}


def review_context(episode, packet, path):
    role = packet['role']
    packet['focus'] = FOCUS[role]
    packet['narration_profile_hash'] = core.digest(episode.s['narration_profile'])
    packet['evidence_format'] = {'narration_evidence': {
        name: {'paragraph': 'Pxxx', 'quote': '该段连续原文', 'reason': prompt}
        for name, prompt in ANCHORS[role].items()}}
    if role == 'narrative':
        blind = path.with_name('first_read_' + packet['input_hash'][:12] + '.json')
        core.write(blind, {k: packet[k] for k in ('title', 'paragraphs', 'input_hash', 'focus', 'evidence_format')})
        return {'first_read': str(blind)}
    if role in ('oral', 'clean'):
        from .story_signals import analyze
        packet['editor_hints'] = analyze(packet['paragraphs'])
    return {}


def validate_review(s, data):
    role = data['role']
    independent(data['reviewer'], s['script']['author'])
    core.require(key(data['evidence']), '审核依据不能为空')
    scores = data.get('scores', {})
    core.require(set(scores) == set(core.SCORES), '必须填写六维评分')
    for name, maximum in core.SCORES.items():
        item = scores[name]
        core.require(isinstance(item, dict) and type(item.get('score')) in (int, float)
                     and 0 <= item['score'] <= maximum and key(item.get('reason')), '评分或理由无效')
    paras = {p['id']: p['text'] for p in s['script']['paragraphs']}
    for issue in data['issues']:
        refs = str(issue.get('paragraph', '')).split('/')
        quote = issue.get('quote')
        core.require(key(quote) and any(quote in paras.get(pid, '') for pid in refs), '问题引文须来自所指段落')
    if data['conclusion'] == 'FAIL':
        core.require(data['issues'], '退修须指出问题位置及处理办法')
        return
    core.require(sum(item['score'] for item in scores.values()) >= 85, '审核低于 85 分，请按退修提交具体问题')
    if role == 'coherence':
        core.require(isinstance(data.get('checks'), dict) and all(data['checks'].get(k) is True for k in
                    ('time','identity','knowledge','causality','transition','repetition','promise')),
                '连贯性检查须为布尔真值')
    dimension = {'oral':'oral','narrative':'structure','fact':'accuracy','coherence':'causality'}.get(role)
    if dimension:
        core.require(data['scores'][dimension]['score'] > 0, '本职审核项为零分不能通过')
    notes = data.get('narration_evidence')
    core.require(isinstance(notes, dict), '请按审核包的 evidence_format 提供原文依据')
    anchors = []
    for name in ANCHORS[role]:
        row = notes.get(name)
        core.require(isinstance(row, dict) and key(row.get('reason')), name + ' 缺少复读说明')
        pid, quote = row.get('paragraph'), row.get('quote')
        core.require(pid in paras and key(quote) and quote in paras[pid], name + ' 引文不属于当前段落')
        anchors.append(pid)
    body = [p['id'] for p in s['paragraph_evidence']['paragraphs'] if p['nature'] != 'GREETING_CLOSING']
    core.require(all(pid in body for pid in anchors), '问候和致谢不能作为情节依据')
    if role == 'narrative':
        positions = [body.index(pid) for pid in anchors]
        core.require(positions == sorted(positions) and positions[0] < positions[-1], '开场、转折、回应须沿故事顺序定位')
        chapters = {p['id']: p.get('chapter') for p in s['paragraph_evidence']['paragraphs']}
        core.require(chapters[anchors[0]] == chapters[body[0]] and chapters[anchors[-1]] == chapters[body[-1]],
                     '开场和结尾回应须分别引自首章和末章')
        core.require(len({key(notes[name]['reason']) for name in ANCHORS[role]}) == 3, '开场、转折和回应不能重复同一句理由')


def report(episode):
    from .story_signals import analyze
    from .story_audit import inspect_state
    s = episode.s
    core.require(s.get('script'), '请先导入口播稿')
    return {'episode': s['episode'], 'input_hash': episode.signature(), 'mode':'ADVISORY',
            'writing_version': s.get('writing_rules', {}).get('version'),
            'signals': analyze(s['script']['paragraphs']), 'audit': inspect_state(s),
            'limits': '仅作定位。须读上下文复核，不据数量判断稿件好坏，不代表实际试听或观众反馈。'}


def ready_for_review(episode, role):
    from .workflow import writer_ready
    from .narration import validate_map
    core.require(role in ANCHORS, '资料与提纲请使用 stage-packet / stage-review')
    writer_ready(episode)
    validate_map(episode)


def reset_script_dependencies(s):
    if s.get('minimax_control_plan'):
        s.setdefault('minimax_control_plan_history', []).append(s.pop('minimax_control_plan'))
        s.pop('timing_calibration', None)
    for name in ('user_audio_acceptance', 'direct_full_audio_measurement', 'direct_audio_policy'):
        s.pop(name, None)
    for claim in s['claims'].values():
        claim.pop('paragraphs', None)


def assignment(s):
    rules = s['writing_rules']['story_editor']
    focus = s['narration_profile']['focus']
    return {
        'goal': rules['goal'],
        'story_focus': focus.get(s.get('story_subtype') or s.get('story_direction'), rules['goal']),
        'opening': rules['opening'],
        'rewrite': rules['rewrite'],
        'example_only': rules['example'],
        'delivery': '先交纯正文。另交逐段证据，叙事段用 chapter 对应章节 id。创作意见只作创意线索。正文之外记录开头取舍及逐段修改理由。',
        'chapters': [{'id': ch['id'], 'before': ch['listener_knows'], 'change': ch['new_information'],
                      'next': ch['transition'], 'claims': ch['claims']} for ch in s['chapter_budget']['chapters']],
        'revision': {'previous_draft': (s.get('script') or {}).get('paragraphs', []),
                     'issues': [i for i in s['issues'].values() if i['status'] in ('OPEN', 'FAILED')]}
    }


def map_task(episode):
    """Generate only mechanical fields. A human or writer must choose evidence."""
    s = episode.s
    profile, script = s['narration_profile'], s['script']
    rows = []
    for para in script['paragraphs']:
        fixed = (para['text'] == profile['greeting'] or
                 (para == script['paragraphs'][-1] and
                  para['text'] == s['writing_rules'].get('closing', {}).get('text')))
        rows.append({'id': para['id'], 'text_hash': core.digest(para['text']),
                     'nature': 'GREETING_CLOSING' if fixed else None,
                     'chapter': None, 'claims': [], 'sources': [], 'qualifications': []})
    template = {'basis_hash': episode.stage_signature('outline'),
                'script_hash': core.digest(script['text']), 'profile_hash': core.digest(profile),
                'paragraphs': rows}
    if s.get('story_subtype') == 'CASE':
        template['case_orientation'] = {'era': {}, 'place': {}, 'people': []}
    if s.get('story_subtype') == 'FOLK_STORY':
        template['version_disclosure'] = ''
    path = episode.path / '03_审核记录/独立任务' / ('mapping_' + episode.signature()[:12] + '.json')
    if not path.exists():
        core.write(path, template)
    return {'template': str(path), 'instruction': '另存后按实际段落填写章节、主张、来源与性质，再用 paragraph-evidence 导入。'}
