"""V3 explicit topic intents, versioned account cards and keyword research.

Mutating entry points are protected by the caller's workflow lock. Research is
performed by the assistant with real sources; packets never claim to be results.
"""
import copy
from pathlib import Path
from .core import read, write, require, digest, now, inside
from .story_history import history, check, ensure_distinct

VERSION = 'account-radar-v3'
DEFAULT = {
    'version': VERSION, 'default_mode': 'direct_topic', 'account': '长灯说史',
    'allowed_objects': ['historical_person', 'historical_event', 'historical_place_context',
                        'historical_institution', 'artifact_archaeology', 'documented_cultural_history'],
    'reject_links': ['same_surname', 'homophone', 'same_character_only', 'abstract_analogy', 'modern_city_name_only'],
    'core_platforms': ['douyin', 'weibo'], 'max_search_requests': 8, 'max_revision_rounds': 2,
    'account_usage_suggestions': True, 'auto_publish': False,
}


def config(root):
    p = root / '00_项目配置/选题双模式配置.json'
    value = read(p) if p.exists() else copy.deepcopy(DEFAULT)
    require(value['default_mode'] in ('direct_topic', 'keyword_to_story'), '未知默认选题模式')
    require(type(value['max_search_requests']) is int and 0 < value['max_search_requests'] <= 8, '研究请求限额无效')
    return value


def binding(root, data, kid):
    keyword = data['keywords'][kid]
    observation_ids = sorted(o['observation_id'] for o in data['observations'].values() if o['keyword_id'] == kid)
    if keyword.get('derived_from_observation_id'):
        observation_ids.append(keyword['derived_from_observation_id'])
    observations = [data['observations'][i] for i in observation_ids]
    return digest({'rules': VERSION, 'profile': config(root), 'keyword': keyword,
                   'entities': [data['entities'][i] for i in keyword['entity_candidates']],
                   'observations': observations,
                   'snapshots': [data['snapshots'][o['snapshot_id']] for o in observations],
                   'source_reviews': [data.get('source_reviews', {}).get(o['snapshot_id']) for o in observations]})


def evidence_valid(evidence):
    return isinstance(evidence, list) and bool(evidence) and all(
        isinstance(e, dict) and isinstance(e.get('url'), str) and e['url'].startswith('https://')
        and e.get('locator') and e.get('excerpt') for e in evidence)


def account_basis(root, value):
    return (value.get('object_kind') in config(root)['allowed_objects']
            and value.get('historical_subject') and value.get('era_identity')
            and value.get('relationship_type') in ('same_object', 'documented_relation')
            and value.get('context_matches') is True and value.get('entity_resolved') is True
            and evidence_valid(value.get('context_evidence'))
            and value.get('why_account') and value.get('scope') and value.get('limitations'))


def review_card(root, payload):
    from . import keyword_radar as radar
    data = radar.state(root); kid = payload.get('keyword_id')
    require(kid in data['keywords'], '未知词条')
    require(payload.get('input_hash') == binding(root, data, kid), '账号审核输入已变化')
    require(payload.get('executor') and payload.get('method') in ('human', 'model'), '缺少实际审核者与方法')
    require(account_basis(root, payload), '账号对象、身份、语境、关系、用法或限制不足；不能只提交usable=true')
    require(isinstance(payload.get('usage'), dict) and all(payload['usage'].get(k) for k in ('title', 'description', 'plain_keyword', 'original_topic_permission')), '缺少逐字段使用说明')
    # No approved platform topic is inferred from an ordinary word or other platform.
    require(not payload['usage'].get('verified_topic'), '本入口不签发已核验平台话题；仅普通关键词建议')
    data.setdefault('account_reviews', {}).setdefault(kid, []).append({**copy.deepcopy(payload), 'at': now(), 'version': VERSION})
    radar.save(root, data)
    return radar.make_report(root, {'mode': 'account-review'})


def evaluate(root, data, row, clock=None):
    from . import keyword_radar as radar
    at = (clock or radar.utcnow)()
    kid = row['keyword_id']; reviews = data.get('account_reviews', {}).get(kid, [])
    rejected = {'keyword_id': kid, 'section': 'REJECTED', 'reason': 'LEGACY_NEEDS_ACCOUNT_REVIEW'}
    if not reviews:
        return rejected
    review = reviews[-1]
    if (review['input_hash'] != binding(root, data, kid) or not account_basis(root, review)
            or not isinstance(review.get('usage'), dict)
            or not all(review['usage'].get(k) for k in ('title', 'description', 'plain_keyword', 'original_topic_permission'))
            or review['usage'].get('verified_topic')):
        return {**rejected, 'reason': 'ACCOUNT_REVIEW_STALE_OR_INCOMPLETE'}
    if not row['evidence_available']:
        return {**rejected, 'reason': 'RAW_EVIDENCE_MISSING'}
    keyword = data['keywords'][kid]
    section = 'HISTORY_BACKUP'
    oid = row.get('observation_id') or keyword.get('derived_from_observation_id')
    obs = data['observations'].get(oid)
    snap = data['snapshots'][obs['snapshot_id']] if obs else None
    app = snap and (snap.get('source_url') or '').startswith('https://') and snap['source_family_id'] in config(root)['core_platforms']
    # A applies to the exact copyable term only, never an extracted short name.
    if (app and row['term_kind'] in ('ORIGINAL', 'TOPIC') and row['term'] == obs['exact_term']
            and row['evidence_status'] == 'OBSERVED' and row['freshness'] == 'CURRENT'
            and snap.get('surface') != 'personalized'):
        section = 'A'
    if app and keyword.get('derived_from_observation_id') and snap['signal_type'] == 'content_attention':
        try:
            raw = radar.raw_content(root, snap)
            fragment = radar.pointer(raw, keyword['extraction_pointer'])
            signal = review.get('content_signal', {})
            recent = snap.get('window_end') and 0 <= (at-radar.timestamp(snap['window_end'])).total_seconds() <= 7*86400
            duration = (radar.timestamp(snap['window_end'])-radar.timestamp(snap['window_start'])).total_seconds() if snap.get('window_start') and snap.get('window_end') else 0
            if (verified_signal(data, snap) and row['term'] in fragment and recent and 0 < duration <= 30*86400
                    and signal.get('subject_is_primary') is True
                    and signal.get('basis') == 'native_recent_attention'
                    and signal.get('observation_id') == oid and evidence_valid(signal.get('evidence'))):
                section = 'B'
        except (ValueError, KeyError, TypeError):
            pass
    card = {**row, 'section': section, 'copyable_term': row['term'], 'keyword_version': digest(keyword),
            'review_hash': digest(review), 'input_hash': review['input_hash'], 'source_observation_id': oid,
            'historical_subject': review['historical_subject'], 'era_identity': review['era_identity'],
            'source_url': snap.get('source_url') if snap else None,
            'original_term': obs['exact_term'] if obs else row['term'],
            'why_account': review['why_account'], 'scope': review['scope'], 'limitations': review['limitations'],
            'usage': review['usage'], 'context_evidence': review['context_evidence'],
            'signal_scope': '内容受关注，词自身搜索热度未核' if section == 'B' else '精确词近期平台信号' if section == 'A' else '历史备选/热度未验证'}
    if section == 'B':
        card.update(raw_value=None, rank=None, list_position=None, rank_basis=None)
    card['card_id'] = 'CARD-' + digest(card)[:24]
    return card


def report_cards(root, data, rows, clock=None):
    evaluated = [evaluate(root, data, r, clock) for r in rows]
    return {'cards': [r for r in evaluated if r['section'] in ('A', 'B')],
            'historical_backups': [r for r in evaluated if r['section'] == 'HISTORY_BACKUP'],
            'rejections': [r for r in evaluated if r['section'] == 'REJECTED']}


def research_path(root, ident):
    import re
    require(isinstance(ident, str) and re.fullmatch(r'RESEARCH-[a-f0-9]{16}', ident), '无效研究会话ID')
    return inside(root, '01_选题库/词条研究/' + ident + '.json')


def save_research(root, session):
    write(research_path(root, session['research_session_id']), session)
    settings = root / '00_项目配置/工作台配置.json'
    if settings.exists() and read(settings).get('output_dir'):
        output = Path(read(settings)['output_dir']).expanduser().resolve()
        require(not output.is_relative_to(root.resolve()) and not root.resolve().is_relative_to(output), '导出与权威目录不可嵌套')
        folder = output / '01_选题库/热门词条库/故事研究' / session['research_session_id']
        write(folder / '研究会话.json', session)
        write(folder / '研究说明.md', '# 词条故事研究\n\n' + session['status'] + '\n\n选词只授权研究，选择合格故事后才建集。原热话题推广资格待单独审核。\n')


def begin_research(root, payload):
    from . import keyword_radar as radar
    data = radar.state(root)
    report_id, card_id = payload.get('report_id'), payload.get('card_id')
    if report_id:
        require(report_id in data['reports'], '未知报告')
        report = data['reports'][report_id]
        matches = [c for c in report.get('cards', []) + report.get('historical_backups', []) if c['card_id'] == card_id]
        require(len(matches) == 1, '卡片不属于指定报告；旧V1泛榜须先按新门禁审核')
        card = matches[0]
        live = next(r for r in radar.rows(root, data) if r['keyword_id'] == card['keyword_id'])
        evaluated = evaluate(root, data, live)
        require(evaluated['section'] != 'REJECTED' and evaluated['input_hash'] == card['input_hash'], '词条或证据已变化，重新审核并选择当前版本')
        selected = {'report_id': report_id, 'report_hash': digest(report), 'card': copy.deepcopy(card),
                    'observation': copy.deepcopy(data['observations'].get(card['source_observation_id'])),
                    'keyword': copy.deepcopy(data['keywords'][card['keyword_id']])}
    else:
        require(isinstance(payload.get('term'), str) and payload['term'].strip(), '需要明确报告卡片或用户指定词')
        require(account_basis(root, payload), '用户词仍须具体历史对象和有据关系，泛词不进入故事研究')
        selected = {'term': payload['term'], 'status': 'USER_SPECIFIED_HEAT_UNVERIFIED', 'account_basis': copy.deepcopy(payload)}
    ident = radar.uid('RESEARCH')
    result = {'research_session_id': ident, 'origin_mode': 'keyword_to_story', 'created_at': now(),
              'selected': selected, 'selected_hash': digest(selected), 'status': 'RESEARCH_REQUIRED',
              'story_history': history(root), 'revision': 0, 'versions': [], 'cards': [], 'receipts': [],
              'request_limit': config(root)['max_search_requests'], 'requests_used': 0,
              'target_cards': [3, 5], 'episode_id': None, 'batch_ids': [],
              'next_action': '先检索可核查事件，再基于资料组织冲突和提纲；真实结果用 research-import 导入，未形成候选前不建集',
              'completion_condition': '至少3个有来源且不重复的合格故事才可形成正式批次；资料不足展示研究卡与缺口'}
    from .directions import enabled, validate
    if enabled(root):
        direction=payload.get('story_direction')
        require(direction, '选词时须明确方向')
        validate(direction,payload.get('story_subtype'))
        result.update(story_direction=direction,story_subtype=payload.get('story_subtype'))
    save_research(root, result)
    return result


def import_research(root, ident, payload):
    s = read(research_path(root, ident))
    require(payload.get('selected_hash') == s['selected_hash'], '研究输入词版本不匹配')
    require(payload.get('base_revision') == s['revision'], '研究版本变化，先恢复当前会话')
    require(not s['batch_ids'], '已形成正式批次的研究不可覆盖；另开研究保留旧版本')
    receipts = payload.get('receipts', [])
    require(isinstance(receipts, list), '请求回执须数组')
    prior_ids = {r['request_id'] for r in s['receipts']}
    for receipt in receipts:
        require(all(receipt.get(k) for k in ('request_id', 'query', 'tool', 'at', 'result_ref')), '每次真实检索须留请求回执')
        require(receipt['request_id'] not in prior_ids, '重复请求回执')
        prior_ids.add(receipt['request_id'])
    require(s['requests_used'] + len(receipts) <= s['request_limit'], '检索请求预算耗尽；换词或切回直接选题')
    require(s['revision'] <= config(root)['max_revision_rounds'], '自动补充轮次耗尽，换词或切回直接选题')
    cards = payload.get('cards')
    require(isinstance(cards, list) and len(cards) <= 10, '研究卡须0—10条')
    checked, prior, ids = [], [], set()
    for card in cards:
        c = copy.deepcopy(card); option = c.get('option', {})
        require(option.get('id') and option['id'] not in ids, '故事卡编号缺失或重复')
        ids.add(option['id']); problems = []
        if c.get('relationship_type') not in ('same_object', 'documented_relation'):
            problems.append('主题类比或无关关系不能进入正式批次')
        if not c.get('relationship_claim') or not evidence_valid(c.get('relationship_evidence')):
            problems.append('缺词与具体故事关系的依据')
        if not evidence_valid(c.get('source_refs')):
            problems.append('缺可核查史料及定位摘录')
        for field in ('historical_subject', 'core_conflict', 'outline_summary', 'disputes', 'adaptation_boundary', 'original_topic_promotion'):
            if not c.get(field): problems.append('缺少'+field)
        # Promotion permission is never granted by finding a related story.
        if c.get('original_topic_promotion') not in ('NOT_APPROVED', 'NOT_APPLICABLE', 'NEEDS_CONTENT_REVIEW'):
            problems.append('原热话题推广资格需单独审核')
        try:
            from .topics import validate_options
            validate_options({'id': 'research-check', 'options': [option], **({k:s.get(k) for k in ('story_direction','story_subtype')} if s.get('story_direction') else {})}, minimum_count=1)
            result = check(root, option['story'], extra_records=prior)
            ensure_distinct(result)
            prior.append({'id': option['id'], 'title': option['title'], 'story': option['story']})
        except (ValueError, KeyError, TypeError) as exc:
            result = {'status': 'REJECTED', 'reason': str(exc)}; problems.append(str(exc))
        origin_card = s['selected'].get('card', {})
        c.update(research_session_id=ident, origin_mode='keyword_to_story', selected_hash=s['selected_hash'],
                 selected_keyword_id=origin_card.get('keyword_id'), selected_keyword_version=origin_card.get('keyword_version'),
                 source_observation_id=origin_card.get('source_observation_id'),
                 research_status='READY' if not problems else 'NEEDS_RESEARCH', gaps=problems, dedup_result=result)
        checked.append(c)
    s['versions'].append({'revision': s['revision'], 'cards': s['cards'], 'status': s['status']})
    s.update(cards=checked, revision=s['revision']+1, receipts=s['receipts']+receipts,
             requests_used=s['requests_used']+len(receipts))
    s['status'] = 'READY_FOR_BATCH' if sum(c['research_status']=='READY' for c in checked)>=3 else 'INSUFFICIENT_STORIES'
    s['next_action'] = 'research-batch 后等待用户选择故事' if s['status']=='READY_FOR_BATCH' else '展示实际研究卡与缺口；限额内补充，耗尽则由用户换词或切回直接选题'
    save_research(root, s)
    return s


def validate_batch(root, batch):
    ident = batch.get('research_session_id')
    if not ident:
        require(batch.get('origin_mode') != 'keyword_to_story', '热词批次缺研究会话')
        return
    s = read(research_path(root, ident))
    require(batch.get('research_revision') == s['revision'] and batch.get('selected_hash') == s['selected_hash'], '研究批次版本不匹配')
    require(batch.get('keyword_research_origin') == s['selected'], '批次来源快照不能被替换')
    approved = {c['option']['id']: c for c in s['cards'] if c['research_status']=='READY'}
    for option in batch['options']:
        require(option['id'] in approved and option == approved[option['id']]['option'], '批次故事须与已审核研究卡精确一致')
    require(len(batch['options']) >= 3, '正式研究批次至少3个合格故事')


def create_batch(root, ident, batch_id):
    from .topics import save_options
    s = read(research_path(root, ident))
    require(s['status'] == 'READY_FOR_BATCH', '不足3条合格故事；展示研究卡与缺口，不创建正式批次')
    batch = {'id': batch_id, 'origin_mode': 'keyword_to_story', 'research_session_id': ident,
             'research_revision': s['revision'], 'selected_hash': s['selected_hash'],
             'keyword_research_origin': copy.deepcopy(s['selected']),
             'options': [c['option'] for c in s['cards'] if c['research_status']=='READY']}
    if s.get('story_direction'): batch.update(story_direction=s['story_direction'], story_subtype=s.get('story_subtype'))
    return save_options(root, batch)


def browse_keywords(root):
    from .keyword_radar import refresh
    report = refresh(root)
    intent_path = root / '01_选题库/选题入口请求.json'
    intents = read(intent_path) if intent_path.exists() else []
    intents.append({'origin_mode':'keyword_to_story','at':now(),'report_id':report['report_id'],'episode_id':None})
    write(intent_path,intents)
    return {**{k:v for k,v in report.items() if k not in ('rows', 'rejections')},
            'origin_mode': 'keyword_to_story', 'status': 'AWAITING_KEYWORD_SELECTION' if report.get('cards') else 'NO_ELIGIBLE_KEYWORDS',
            'next_actions': ['选择报告中的card_id后 research-start', '直接选题（用户选择后才切换）'], 'episode_id': None}


def verified_signal(data, snap):
    if snap.get('evidence_verified'):
        return True
    review = data.get('source_reviews', {}).get(snap['snapshot_id'])
    return bool(review and review['input_hash'] == digest(snap))


def review_source(root, payload):
    """Record a real human source check. Schema validation is not an independent audit."""
    from . import keyword_radar as radar
    from urllib.parse import urlparse
    data = radar.state(root); sid = payload.get('snapshot_id')
    require(sid in data['snapshots'], '未知快照')
    snap = data['snapshots'][sid]
    require(payload.get('input_hash') == digest(snap), '来源审核输入已变化')
    require(payload.get('method') == 'human' and payload.get('executor') and evidence_valid(payload.get('evidence')), '平台信号须记录真实人工来源核验')
    require(payload.get('scope') and payload.get('metric_semantics') and payload.get('surface'), '缺时间/指标/取数表面说明')
    require(snap.get('source_updated_at') or snap.get('window_start') and snap.get('window_end'), '缺真实近期时间依据，不能升级热门信号')
    host = urlparse(snap.get('source_url') or '').hostname or ''
    family = snap['source_family_id']
    domains = {'douyin':('douyin.com',), 'weibo':('weibo.com','weibo.cn')}
    require(family in domains and any(host==domain or host.endswith('.'+domain) for domain in domains[family]), '核心App来源入口不匹配')
    radar.raw_content(root, snap)
    require(payload['surface'] != 'personalized' and snap.get('surface') != 'personalized', '个性化推荐不签发全平台热门资格')
    data.setdefault('source_reviews', {})[sid] = {**copy.deepcopy(payload), 'at':now()}
    data['reviews'].append({'target':sid,'method':'human_source_review',**copy.deepcopy(payload),'at':now()})
    radar.save(root,data)
    return radar.make_report(root,{'mode':'source-review'})


def record_selection(root, batch, episode_id):
    if batch.get('research_session_id'):
        session = read(research_path(root, batch['research_session_id']))
        session.update(episode_id=episode_id, status='PROJECT_CREATED')
        save_research(root, session)
