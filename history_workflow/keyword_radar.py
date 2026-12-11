"""Public keyword evidence library. All mutations run under core.exclusive.

One atomic authority, immutable reports and shared raw archives. No episode writes,
selection bindings, model calls, timers, credentials or publishing side effects.
"""
from __future__ import annotations

import copy
import csv
import hashlib
import io
import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

from .core import WorkflowError, digest, file_hash, inside, read, require, write

VERSION = 'keyword-radar/1'
URL = 'https://top.baidu.com/board?tab=realtime'
DEFAULT = {
    'schema': 1, 'version': VERSION, 'selection_binding': 'disabled',
    'promotion_matching': 'disabled', 'max_sources': 3, 'max_items': 50,
    'stale_seconds': 10800, 'max_response_bytes': 4000000,
    'sources': [
        {'source_id': 'baidu_realtime', 'platform': '百度', 'source_family_id': 'baidu',
         'signal_type': 'hot_list', 'access': 'public_page', 'enabled': False,
         'status': 'NOT_TESTED', 'interval_seconds': 1800, 'url': URL},
        {'source_id': 'douyin_hot_words', 'platform': '抖音', 'source_family_id': 'douyin',
         'signal_type': 'hot_list', 'access': 'official_api', 'enabled': False,
         'status': 'NOT_CONFIGURED', 'interval_seconds': 7200},
    ]}
KINDS = {'ORIGINAL', 'ENTITY', 'EXPANSION', 'TOPIC', 'EVERGREEN', 'CUSTOM', 'ANNIVERSARY'}
OBJECTS = {'人物', '地点', '事件', '朝代/政权', '制度/官职', '文物/考古', '作品/典故', '民俗/节令', '其他'}


def utcnow():
    return datetime.now(timezone.utc)


def timestamp(value):
    require(isinstance(value, str), '时间必须为带时区ISO8601')
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise WorkflowError('无效ISO8601时间') from exc
    require(parsed.tzinfo is not None, '时间缺少时区')
    return parsed


def uid(prefix):
    return prefix + '-' + uuid.uuid4().hex[:16]


def config(root):
    path = root / '00_项目配置/热门词条雷达配置.json'
    value = read(path) if path.exists() else copy.deepcopy(DEFAULT)
    require(value.get('selection_binding') == 'disabled' and value.get('promotion_matching') == 'disabled', '首期不支持采用或推广匹配')
    for key, upper in [('max_sources', 3), ('max_items', 50), ('stale_seconds', 86400), ('max_response_bytes', 8000000)]:
        require(type(value.get(key)) is int and 0 < value[key] <= upper, '配置范围无效：' + key)
    for source in value['sources']:
        source['role'] = 'core' if source['source_family_id'] in ('douyin', 'weibo') else 'auxiliary'
    if not any(s['source_family_id']=='weibo' for s in value['sources']):
        value['sources'].append({'source_id':'weibo_hot', 'platform':'微博', 'source_family_id':'weibo', 'signal_type':'hot_list', 'access':'NOT_CONFIGURED', 'enabled':False, 'status':'NOT_CONFIGURED', 'interval_seconds':1800, 'role':'core'})
    ids = [s['source_id'] for s in value['sources']]
    require(len(ids) == len(set(ids)), '来源ID重复')
    for s in value['sources']:
        require(type(s.get('interval_seconds')) is int and s['interval_seconds'] >= (7200 if s['source_id'] == 'douyin_hot_words' else 1800), '获取间隔低于首期下限')
    return value


def base(root):
    return root / '01_选题库/热门词条库'


def state(root):
    path = base(root) / 'state.json'
    return read(path) if path.exists() else {'schema': 1, 'keywords': {}, 'observations': {}, 'entities': {}, 'snapshots': {}, 'reviews': [], 'runs': {}, 'reports': {}, 'favorites': {}, 'latest_report_id': None}


def save(root, data):
    write(base(root) / 'state.json', data)


def redact(value):
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items() if not re.search(r'token|cookie|authorization|password|secret|api.?key', k, re.I)}
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, str):
        value = re.sub(r'(?i)(Bearer\s+)[\w.\-]+', r'\1[REDACTED]', value)
        return re.sub(r'(?i)((?:access_token|token|api_key|password|secret)=)[^&\s"<>]+', r'\1[REDACTED]', value)
    return value


def archive(root, value):
    # Same raw directory as the existing hotspot store; no second snapshot service.
    cleaned = redact(value)
    raw = json.dumps(cleaned, ensure_ascii=False, sort_keys=True).encode()
    sha = hashlib.sha256(raw).hexdigest()
    path = root / '01_选题库/热点中心/production/00_原始快照' / (sha + '.json')
    if path.exists():
        require(file_hash(path) == sha, '原始归档哈希冲突')
    else:
        write(path, raw.decode())
    return {'path': str(path.relative_to(root)), 'sha256': sha, 'secrets_removed': True}


def raw_content(root, snap):
    ref = snap['raw']
    path = inside(root, ref['path'])
    require(path.is_file() and file_hash(path) == ref['sha256'], '原始证据缺失或哈希变化')
    return read(path)


def pointer(value, location):
    require(isinstance(location, str) and location.startswith('/'), '原文定位须为JSON Pointer')
    try:
        for part in location[1:].split('/'):
            key = part.replace('~1', '/').replace('~0', '~')
            value = value[int(key)] if isinstance(value, list) else value[key]
    except (KeyError, IndexError, ValueError, TypeError) as exc:
        raise WorkflowError('原文定位不存在') from exc
    return value


def classify(term):
    # Retrieval hints only. Never resolves an identity from a substring.
    hints = [label for label, words in {
        '文物/考古': ('文物', '考古', '遗址', '博物馆'),
        '民俗/节令': ('民俗', '节气', '端午', '清明'),
        '作品/典故': ('典故', '古籍'),
    }.items() if any(w in term for w in words)]
    contexts = [label for label, words in {
        '博物馆': ('博物馆',), '文旅': ('旅游', '古城', '景区'),
        '考古发现': ('考古', '出土'), '影视/游戏': ('演员', '电视剧', '游戏'),
    }.items() if any(w in term for w in words)]
    return {'object_type': hints[0] if len(hints) == 1 else '其他',
            'historical_relevance': '待消歧', 'context': contexts or ['未知'],
            'identity_status': 'UNRESOLVED', 'rule_hints': hints,
            'method': '标题关键词检索线索；未作身份或史实确认', 'version': VERSION}


def metric(value):
    require(value is None or type(value) in (str, int, float), '指标类型无效')
    parsed = None
    if value is not None:
        try:
            number = Decimal(str(value))
            require(number.is_finite() and number >= 0, '指标须为有限非负值')
            parsed = str(number)
        except InvalidOperation:
            pass
    return {'raw_value': value, 'parsed_value': parsed}


def parse_baidu(html):
    match = re.search(r'<!--s-data:(.*?)-->', html, re.S)
    require(match, '百度页面结构漂移或访问受限：缺少s-data')
    try:
        value = json.loads(match[1])
        cards = value['data']['cards']
        selected = [(i, c) for i, c in enumerate(cards) if c.get('component') == 'hotList' and c.get('typeName') == 'realtime']
        require(len(selected) == 1, '榜单结构不明确')
        ci, card = selected[0]
        require(isinstance(card['content'], list) and card['content'], '百度协议不接受空榜单')
        rows = []
        for i, item in enumerate(card['content']):
            require(isinstance(item.get('word'), str) and item['word'].strip(), '百度原词字段漂移')
            require(isinstance(item.get('hotScore'), str) and re.fullmatch(r'\d+', item['hotScore']), '百度指数字段漂移')
            loc = f'/data/cards/{ci}/content/{i}'
            rows.append({'term': item['word'], 'term_pointer': loc + '/word',
                         'metric_pointer': loc + '/hotScore', 'metric_name': '热搜指数',
                         'unit': '平台指数', 'raw_value': item['hotScore'],
                         'rank': None, 'list_position': i + 1, 'rank_basis': 'list_position',
                         'is_pinned': item.get('isTop') is True})
        source_raw = card.get('updateTime')
        source_time = datetime.fromtimestamp(int(source_raw), timezone.utc).isoformat() if source_raw and re.fullmatch(r'\d{10}', str(source_raw)) else None
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise WorkflowError('百度字段结构校验失败') from exc
    return value, rows, source_time, source_raw


def ingest(root, data, payload, clock=utcnow):
    """Validate all fields before committing; caller saves one atomic state."""
    at = clock()
    require(not payload.get('is_fixture') or payload.get('environment') == 'test', '构造样本须隔离到测试环境')
    fetched = payload.get('fetched_at')
    fetched_time = timestamp(fetched)
    require(fetched_time <= at, '观测时间在未来，须隔离复核')
    updated = payload.get('source_updated_at')
    if updated:
        require(timestamp(updated) <= at and timestamp(updated) <= fetched_time, '源时间异常，须隔离复核')
    for key in ('source_id', 'source_family_id', 'platform', 'signal_type'):
        require(isinstance(payload.get(key), str) and payload[key], '缺少来源字段：' + key)
    require(isinstance(payload.get('source_url'), str) and payload['source_url'].startswith('https://') or payload.get('source_url') is None and payload.get('source_absence_reason'), '来源须为可定位HTTPS链接；未知需说明')
    require(payload.get('raw') is not None or payload.get('raw_ref'), '导入需要原始内容或已验证公共快照引用')
    raw_ref = payload.get('raw_ref') or archive(root, payload['raw'])
    raw = raw_content(root, {'raw': raw_ref})
    items = payload.get('items')
    require(isinstance(items, list) and len(items) <= 1000, 'items须为不超过1000条的数组')
    require(items or payload.get('allow_empty') is True, '未声明有效空结果')
    ident = payload.get('snapshot_id') or 'SNAP-' + digest([payload['source_id'], fetched, raw_ref['sha256']])[:24]
    signature = digest({'payload': {k: v for k, v in payload.items() if k != 'raw'}, 'raw_sha256': raw_ref['sha256']})
    if ident in data['snapshots']:
        require(data['snapshots'][ident]['input_hash'] == signature, '同一快照ID不可覆盖')
        return ident
    snap = {k: payload.get(k) for k in ('source_id', 'source_family_id', 'platform', 'signal_type', 'source_url', 'source_absence_reason', 'fetched_at', 'source_updated_at', 'source_time_raw', 'region', 'language', 'device', 'window_start', 'window_end', 'window_seconds', 'aggregation', 'cache_status', 'surface')}
    snap.update(snapshot_id=ident, input_hash=signature, raw=raw_ref, imported_at=at.isoformat(),
                parser_version=payload.get('parser_version', 'manual/1'), source_time_confidence='SOURCE_DECLARED' if updated else 'UNKNOWN',
                coverage={'returned_count': len(items), 'retained_count': min(len(items), config(root)['max_items']), 'truncated': len(items) > config(root)['max_items'] or payload.get('truncated', False)},
                evidence_verified=payload.get('_trusted_adapter') is True,
                observations=[], status='SUCCESS' if items else 'EMPTY_VALID')
    pending = []
    for i, item in enumerate(items):
        term = item.get('term')
        require(isinstance(term, str) and term.strip(), '词条不能为空')
        require(pointer(raw, item.get('term_pointer')) == term, '原词与快照不一致')
        value = item.get('raw_value')
        if 'raw_value' in item:
            require(pointer(raw, item.get('metric_pointer')) == value, '指标与原文不一致')
        rank = item.get('rank')
        require(rank is None or type(rank) is int and rank > 0, '排名须为正整数或null')
        if rank is not None:
            require(pointer(raw, item.get('rank_pointer')) == rank, '排名与原文不一致')
        loc = item['term_pointer']
        kid = 'KW-' + digest([payload['source_family_id'], payload['signal_type'], term])[:24]
        oid = 'OBS-' + digest([ident, loc])[:24]
        obs = {'observation_id': oid, 'keyword_id': kid, 'snapshot_id': ident, 'exact_term': term,
               'rank': rank, 'rank_basis': 'rank' if rank is not None else 'list_position',
               'list_position': i + 1, 'metric_name': item.get('metric_name'), 'unit': item.get('unit'),
               'metric_presence': 'missing' if 'raw_value' not in item else 'unknown' if value is None else 'present',
               **metric(value), 'term_pointer': loc, 'metric_pointer': item.get('metric_pointer'),
               'rank_pointer': item.get('rank_pointer'), 'is_pinned': item.get('is_pinned', False)}
        pending.append((kid, term, obs))
    # Validate every returned row even if the retained view is truncated.
    for kid, term, obs in pending[:config(root)['max_items']]:
        data['keywords'].setdefault(kid, {'keyword_id': kid, 'term': term, 'term_kind': 'ORIGINAL', 'classification': classify(term), 'entity_candidates': [], 'archived': False})
        data['observations'][obs['observation_id']] = obs
        snap['observations'].append(obs['observation_id'])
    data['snapshots'][ident] = snap
    data['reviews'].append({'target': ident, 'input_hash': signature, 'method': 'deterministic_pointer_comparison', 'executor': VERSION, 'at': at.isoformat(), 'scope': '原词、提供的排名、指标逐字段与快照一致；不证明来源真实性或事件事实', 'status': 'PASS'})
    return ident


def import_file(root, payload, clock=utcnow):
    require('_trusted_adapter' not in payload, '手工输入不可声明适配器信任')
    require(not payload.get('is_fixture'), '生产导入拒绝构造样本；测试使用临时目录和内部接口')
    data = state(root)
    ident = ingest(root, data, payload, clock)
    save(root, data)
    return make_report(root, {'mode': 'import', 'snapshot_id': ident}, clock)


def fetch_baidu(limit):
    request = Request(URL, headers={'User-Agent': 'HistoryKeywordRadar/1.0 (public board reader)'})
    with urlopen(request, timeout=15) as response:
        content = response.read(limit + 1)
        require(len(content) <= limit, '来源响应超过大小限额')
        return content.decode('utf-8'), {'status': response.status, 'date': response.headers.get('Date')}


def refresh(root, operation_id=None, clock=utcnow, fetcher=fetch_baidu):
    settings = config(root)
    data = state(root)
    operation_id = operation_id or uid('OP')
    existing = next((r for r in data['runs'].values() if r['operation_id'] == operation_id), None)
    if existing and existing.get('report_id'):
        return show(root, existing['report_id'], clock=clock)
    run = existing or {'run_id': uid('RUN'), 'operation_id': operation_id, 'started_at': clock().isoformat(), 'sources': [], 'config': settings, 'config_hash': digest(settings), 'requests': 0, 'cache_hits': 0, 'model_calls': 0, 'tokens': None, 'third_party_cost': None, 'cost_unknown_reason': '无计费回执；未调用模型', 'status': 'RUNNING'}
    if existing:
        settings = run['config']
    data['runs'][run['run_id']] = run
    completed = {s['source_id'] for s in run['sources']}
    enabled = sum(1 for s in run['sources'] if s['status'] != 'NOT_CONFIGURED')
    for source in settings['sources']:
        sid = source['source_id']
        if sid in completed:
            continue
        result = {'source_id': sid, 'platform': source['platform'], 'requested': False, 'snapshot_id': None}
        if not source.get('enabled') or sid != 'baidu_realtime':
            result.update(status='NOT_CONFIGURED', reason='未启用或缺少已实现适配器；未发送请求')
        elif enabled >= settings['max_sources']:
            result.update(status='BUDGET_SKIPPED', reason='来源预算上限')
        else:
            enabled += 1
            snaps = [s for s in data['snapshots'].values() if s['source_id'] == sid and s['evidence_verified']]
            latest = max(snaps, key=lambda s: timestamp(s['fetched_at']), default=None)
            attempts = [timestamp(r['attempted_at']) for old in data['runs'].values() for r in old['sources'] if r['source_id'] == sid and r.get('attempted_at')]
            if latest and (clock() - timestamp(latest['fetched_at'])).total_seconds() < 0:
                result.update(status='FAILED', reason='时钟回退；隔离缓存且不请求')
            elif latest and (clock() - timestamp(latest['fetched_at'])).total_seconds() < source['interval_seconds']:
                result.update(status='CACHE', snapshot_id=latest['snapshot_id'], observed_at=latest['fetched_at'])
                run['cache_hits'] += 1
            elif attempts and (clock() - max(attempts)).total_seconds() < source['interval_seconds']:
                result.update(status='RATE_LIMITED', reason='上次请求仍在间隔内；失败也不绕过配额')
            else:
                result.update(requested=True, attempted_at=clock().isoformat(), status='IN_PROGRESS')
                run['requests'] += 1
                run['sources'].append(result)
                save(root, data)  # Interrupted requests remain explicit, not silently repeated.
                try:
                    html, receipt = fetcher(settings['max_response_bytes'])
                    ref = archive(root, {'html': html, 'response': receipt})
                    result['response_raw'] = ref
                    parsed, rows, updated, source_raw = parse_baidu(html)
                    payload = {**source, 'raw': parsed, 'items': rows,
                               'fetched_at': clock().isoformat(), 'source_updated_at': updated,
                               'source_time_raw': source_raw, 'source_url': URL,
                               'parser_version': 'baidu-s-data/1', 'cache_status': 'UPSTREAM_UNKNOWN',
                               '_trusted_adapter': True}
                    ident = ingest(root, data, payload, clock)
                    data['snapshots'][ident]['response_raw'] = ref
                    result.update(status='SUCCESS', snapshot_id=ident)
                except HTTPError as exc:
                    body = exc.read(settings['max_response_bytes']).decode('utf-8', errors='replace')
                    result.update(status='FAILED', response_raw=archive(root, {'status': exc.code, 'body': body}), error=f'HTTP {exc.code}')
                except Exception as exc:
                    result.update(status='FAILED', error=redact(str(exc))[:500])
                    if 'response_raw' not in result:
                        result.update(response_raw=None, absence_reason='未获得可保存响应')
                save(root, data)
                continue
        run['sources'].append(result)
        save(root, data)
    if settings.get('app_discovery_enabled', False):
        from .app_discovery import discover
        run['app_discovery'] = discover(root, data, clock)
        run['app_requests'] = sum(r['requested'] for r in run['app_discovery'])
    statuses = [s['status'] for s in run['sources']]
    run['status'] = ('NOT_CONFIGURED' if all(s == 'NOT_CONFIGURED' for s in statuses) else 'SUCCESS' if all(s in ('SUCCESS', 'CACHE', 'EMPTY_VALID') for s in statuses) else 'PARTIAL' if any(s in ('SUCCESS', 'CACHE', 'EMPTY_VALID') for s in statuses) else 'FAILED')
    run['finished_at'] = clock().isoformat()
    save(root, data)
    report = make_report(root, {'mode': 'refresh', 'run_id': run['run_id'], 'coverage': run['sources'], 'status': run['status']}, clock)
    data = state(root)
    data['runs'][run['run_id']]['report_id'] = report['report_id']
    save(root, data)
    return report


def freshness(snap, at, seconds):
    observed_age = (at - timestamp(snap['fetched_at'])).total_seconds()
    source_age = (at - timestamp(snap['source_updated_at'])).total_seconds() if snap.get('source_updated_at') else None
    if observed_age < 0 or source_age is not None and source_age < 0:
        return 'CLOCK_ANOMALY'
    if observed_age > seconds or source_age is not None and source_age > seconds:
        return 'STALE'
    return 'SOURCE_TIME_UNKNOWN' if source_age is None else 'CURRENT'


def rows(root, data, clock=utcnow):
    from .discovery import verified_signal
    at, settings = clock(), config(root)
    out = []
    for keyword in data['keywords'].values():
        kid = keyword['keyword_id']
        observations = [o for o in data['observations'].values() if o['keyword_id'] == kid]
        obs = max(observations, key=lambda o: timestamp(data['snapshots'][o['snapshot_id']]['fetched_at']), default=None)
        parent = data['observations'].get(keyword.get('derived_from_observation_id'))
        evidence = obs or parent
        snap = data['snapshots'][evidence['snapshot_id']] if evidence else None
        age = freshness(snap, at, settings['stale_seconds']) if snap else 'UNKNOWN'
        available = True
        if snap:
            try:
                raw_content(root, snap)
            except (OSError, WorkflowError, ValueError):
                available = False
        observed = bool(obs and verified_signal(data, snap) and snap['signal_type'] in ('hot_list', 'search_trend') and age in ('CURRENT', 'SOURCE_TIME_UNKNOWN') and available)
        evidence_status = 'OBSERVED' if observed else 'EXPANSION' if keyword['term_kind'] == 'EXPANSION' else 'DERIVED_CONTEXT' if parent else 'UNKNOWN'
        out.append({**keyword, 'evidence_status': evidence_status, 'freshness': age,
                    'evidence_available': available, 'observation_id': obs['observation_id'] if obs else None,
                    'snapshot_id': snap['snapshot_id'] if snap else None,
                    'source': snap['platform'] if snap else keyword.get('platform'),
                    'source_family_id': snap['source_family_id'] if snap else None,
                    'observed_at': snap['fetched_at'] if snap else None,
                    'source_updated_at': snap['source_updated_at'] if snap else None,
                    'rank': obs['rank'] if obs else None, 'rank_basis': obs['rank_basis'] if obs else None,
                    'list_position': obs['list_position'] if obs else None,
                    'raw_value': obs['raw_value'] if obs else None,
                    'metric_name': obs['metric_name'] if obs else None,
                    'favorite': data['favorites'].get(kid, {}).get('enabled', False),
                    'note': ('父词热点，单词热度未知' if snap['evidence_verified'] and available and age in ('CURRENT', 'SOURCE_TIME_UNKNOWN') else '父词语境待核或已过期，单词热度未知') if parent else '仅限定来源的关注观测，不证明事件属实' if observed else '线索/热度未知'})
    return sorted(out, key=lambda r: (r['evidence_status'] != 'OBSERVED', r['source'] or '', r['list_position'] or 9999, r['keyword_id']))


def make_report(root, context=None, clock=utcnow):
    data = state(root)
    all_rows = rows(root, data, clock)
    context = copy.deepcopy(context or {'mode': 'show'})
    if 'coverage' not in context and data['runs']:
        last_run = max(data['runs'].values(), key=lambda r: timestamp(r['started_at']))
        context['coverage'] = last_run['sources']
        context['coverage_run_id'] = last_run['run_id']
        context['coverage_recorded_at'] = last_run.get('finished_at', last_run['started_at'])
    from .discovery import report_cards
    assessed = report_cards(root, data, all_rows, clock)
    originals = assessed['cards'][:12]
    others = []
    from .discovery import verified_signal
    core = {s['source_family_id'] for s in data['snapshots'].values() if s['source_family_id'] in ('douyin','weibo') and verified_signal(data,s) and freshness(s,clock(),config(root)['stale_seconds'])=='CURRENT'}
    context['core_app_status'] = 'VERIFIED_BOTH_CORE_SNAPSHOTS' if len(core)==2 else 'PARTIAL' if core else 'NO_VERIFIED_CORE_APP_COLLECTION'
    context['core_snapshot_coverage'] = sorted(core)
    app_runs = list(data.get('app_discovery_runs', []))
    context['discovery_routes'] = []
    for platform in ('douyin', 'weibo'):
        item = {'platform': platform, 'board': 'NOT_CONFIGURED', 'vertical': 'NOT_CONFIGURED', 'reserved_vertical_queries': 3}
        for route in ('board', 'vertical'):
            latest = next((r for r in reversed(app_runs) if r['platform']==platform and r['route']==route), None)
            if latest: item[route] = {k:v for k,v in latest.items() if k != 'arguments'}
        context['discovery_routes'].append(item)
    report = {'report_id': uid('REPORT'), 'created_at': clock().isoformat(), 'version': VERSION,
              'selection_binding': 'disabled', 'promotion_matching': 'disabled',
              'context': context, 'sources': config(root)['sources'],
              'summary': originals + others, 'rows': all_rows, **assessed,
              'account_rules_version': 'account-radar-v3',
              'eligible_count': len(assessed['cards']),
              'empty_action': '无合格词时可由用户切换直接选题；不自动出常青故事',
              'review_scope': '确定性字段映射已核验；分类为规则线索；人工分类金标准和三时点验收尚未完成'}
    data['reports'][report['report_id']] = report
    data['latest_report_id'] = report['report_id']
    save(root, data)
    export(root, report, data, clock)
    return report


def markdown(report):
    def cell(v):
        return str(v if v is not None else '未知').replace('|', '\\|').replace('\n', ' ')
    lines = ['# 热门词条雷达', '', f"报告：{report['report_id']}　生成：{report['created_at']}",
             '只更新词库；收藏不等于采用。下表最多12项，完整数据见JSON/CSV。', '',
             '本次来源覆盖：' + json.dumps(report['context'].get('coverage', report['sources']), ensure_ascii=False), '',
             '|词条|类型/对象|当前语境|来源|排名/列表位置|原指标|观测时间|证据/时效|收藏|',
             '|---|---|---|---|---|---|---|---|---|']
    for row in report['summary']:
        c = row['classification']
        lines.append('|' + '|'.join(cell(v) for v in [row['term'], row['term_kind']+'/'+c['object_type'], '/'.join(c['context']), row['source'], f"{row['rank_basis']}:{row['rank'] or row['list_position']}" if row['observation_id'] else None, row['raw_value'], row['observed_at'], row['evidence_status']+'/'+row['freshness']+'；'+row['note'], row['favorite']]) + '|')
    lines += ['', '合格A/B卡片：'+str(len(report.get('cards', [])))+'条。无结果可选择直接选题，不自动切换。']
    for card in report.get('cards', [])[:12]:
        lines += ['', '### '+cell(card['copyable_term'])+'（'+card['section']+'）', card['card_id'],
                  '历史对象：'+cell(card['historical_subject'])+'；'+cell(card['era_identity']),
                  '适用理由：'+cell(card['why_account']), '范围：'+cell(card['scope']),
                  '使用建议：'+cell(json.dumps(card['usage'],ensure_ascii=False)),
                  '限制：'+cell(card['limitations']), '信号：'+cell(card['signal_scope']),
                  '原始入口：'+cell(card['source_url'])]
    lines += ['', report['review_scope'], '未知源更新时间明确标记；没有全网热度分、流量预测或自动采用。']
    return '\n'.join(lines) + '\n'


def export(root, report, data=None, clock=utcnow):
    data = data or state(root)
    from .discovery import report_cards
    assessed = report_cards(root, data, rows(root, data, clock), clock)
    allowed = {c['card_id'] for c in assessed['cards']}
    report = copy.deepcopy(report)
    report['cards'] = [c for c in report.get('cards', []) if c['card_id'] in allowed]
    report['summary'] = report['cards'][:12]
    destinations = [base(root)]
    settings_path = root / '00_项目配置/工作台配置.json'
    settings = read(settings_path) if settings_path.exists() else {}
    if settings.get('output_dir'):
        output = Path(settings['output_dir']).expanduser().resolve()
        require(not output.is_relative_to(root.resolve()) and not root.resolve().is_relative_to(output), '导出路径与工作区不可嵌套')
        destinations.append(output / '01_选题库/热门词条库')
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    fields = ['keyword_id', 'term', 'term_kind', 'source', 'rank', 'rank_basis', 'list_position', 'raw_value', 'observed_at', 'source_updated_at', 'evidence_status', 'freshness', 'favorite']
    writer.writerow(fields)
    for row in report.get('cards', []):
        values = [str(row.get(k)) if row.get(k) is not None else '' for k in fields]
        writer.writerow(["'" + v if v.lstrip().startswith(('=', '+', '-', '@', '\t', '\r', '\n')) or v.startswith(('\t', '\r', '\n')) else v for v in values])
    favorites = ['# 收藏词条', '', '收藏不等于采用；身份、事实和热度须另行核对。', '']
    favorites += [f"- {data['keywords'][k]['term']}（{k}）：{v.get('reason', '')}" for k, v in data['favorites'].items() if v['enabled']]
    for dest in destinations:
        immutable = dest / '按次报告' / (report['report_id'] + '.json')
        if immutable.exists():
            require(read(immutable) == report, '报告ID不可覆盖')
        else:
            write(immutable, report)
            write(immutable.with_suffix('.md'), markdown(report))
        write(dest / '词条总览.md', markdown(report))
        write(dest / '词条总表.csv', buffer.getvalue())
        write(dest / '词条总表.json', {k:v for k,v in report.items() if k not in ('rows', 'rejections')})
        write(dest / '账号可用热门词条.md', markdown(report))
        for section, filename in [('A', 'A_直接观测词.txt'), ('B', 'B_内容关注词.txt')]:
            write(dest / filename, '\n'.join(c['copyable_term'] for c in report.get('cards', []) if c['section']==section)+'\n')
        write(dest / '逐词使用映射.json', report.get('cards', []))
        write(dest / '平台话题明细.json', {'topics': [], 'note': '未独立核验平台话题，只有普通关键词建议'})
        write(dest / '历史备选_热度待核.md', '# 历史备选（热度待核）\n\n'+'\n'.join(c['term']+'：'+c['scope'] for c in report.get('historical_backups', [])))
        write(dest / '来源覆盖与问题.md', '# 来源覆盖与问题\n\n'+json.dumps(report['context'],ensure_ascii=False,indent=2))
        write(dest / '收藏词条.md', '\n'.join(favorites)+'\n')
        write(dest / '导入入口/说明.md', '# 导入入口\n\n此处只是交接资料。使用 radar import JSON显式导入；不自动监听、不双向同步。\nJSON契约见工作区 docs/keyword-radar.md。CSV须先按契约转换JSON并提供原始证据；链接本身不证明热度。\n')


def favorite(root, report_id, keyword_id=None, index=None, enabled=True, reason='', clock=utcnow):
    data = state(root)
    require(report_id in data['reports'], '收藏必须指定已有report_id')
    report = data['reports'][report_id]
    if index is not None:
        require(keyword_id is None and 1 <= index <= len(report['summary']), '收藏序号超出指定报告')
        keyword_id = report['summary'][index-1]['keyword_id']
    require(any(r['keyword_id'] == keyword_id for r in report['rows']), '词ID不属于指定报告')
    value = {'enabled': enabled, 'reason': reason, 'at': clock().isoformat(), 'report_id': report_id}
    data['favorites'][keyword_id] = value
    data['reviews'].append({'method': 'user_favorite', 'target': keyword_id, **value})
    save(root, data)
    return make_report(root, {'mode': 'favorite', 'keyword_id': keyword_id}, clock)


def add_term(root, payload, clock=utcnow):
    data = state(root)
    kind, term = payload.get('term_kind'), payload.get('term')
    require(kind in KINDS - {'ORIGINAL'}, '原词须快照导入')
    require(isinstance(term, str) and term.strip(), '词条不能为空')
    if kind == 'TOPIC':
        require(payload.get('topic_id') and payload.get('topic_url', '').startswith('https://') and payload.get('platform'), '平台话题须提供topic_id、原页面和平台；仍标待核，不推断流量')
    parent_id = payload.get('derived_from_observation_id')
    if kind == 'ENTITY':
        require(parent_id in data['observations'], '实体须绑定具体父观测')
        obs = data['observations'][parent_id]
        fragment = pointer(raw_content(root, data['snapshots'][obs['snapshot_id']]), payload.get('extraction_pointer'))
        require(isinstance(fragment, str) and term in fragment, '实体提取片段不含该词')
    elif parent_id:
        require(parent_id in data['observations'], '父观测不存在')
    require(not any(payload.get(k) is not None for k in ('rank', 'raw_value', 'hot_score')), '派生词不得继承热度')
    kid = 'KW-' + digest([kind, term, parent_id, payload.get('extraction_pointer'), payload.get('topic_id'), payload.get('platform')])[:24]
    data['keywords'].setdefault(kid, {'keyword_id': kid, 'term': term, 'term_kind': kind, 'derived_from_observation_id': parent_id,
                                    'extraction_pointer': payload.get('extraction_pointer'), 'topic_id': payload.get('topic_id'), 'topic_url': payload.get('topic_url'), 'platform': payload.get('platform'), 'classification': classify(term), 'entity_candidates': [], 'archived': False})
    save(root, data)
    return make_report(root, {'mode': 'add', 'keyword_id': kid}, clock)


def inspect(root, keyword_id):
    data = state(root)
    require(keyword_id in data['keywords'], '未知词ID')
    keyword = data['keywords'][keyword_id]
    from .discovery import binding
    obs = [o for o in data['observations'].values() if o['keyword_id'] == keyword_id or o['observation_id'] == keyword.get('derived_from_observation_id')]
    snaps = [data['snapshots'][i] for i in dict.fromkeys(o['snapshot_id'] for o in obs)]
    return {'keyword': keyword, 'entities': [data['entities'][eid] for eid in keyword['entity_candidates']], 'input_hash': digest(keyword), 'account_input_hash': binding(root, data, keyword_id), 'observations': obs, 'snapshots': snaps, 'reviews': [r for r in data['reviews'] if r['target'] in [keyword_id] + [s['snapshot_id'] for s in snaps]], 'trend': trend(data, keyword_id)}


def import_hotspot(root, snapshot_id, clock=utcnow):
    """Read-only bridge: preserve the public snapshot ID and original archive ref."""
    folder = root / '01_选题库/热点中心/production'
    database = folder / '01_规范化数据/hotspots.sqlite'
    require(database.is_file(), '旧热点数据库不存在')
    with sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True) as db:
        row = db.execute("SELECT body,hash FROM documents WHERE kind='snapshot' AND id=? ORDER BY version DESC LIMIT 1", (snapshot_id,)).fetchone()
        require(row, '旧热点快照不存在')
        old = json.loads(row[0])
        require(hashlib.sha256(json.dumps(old, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest() == row[1], '旧快照数据库哈希不匹配')
        require(not db.execute("SELECT 1 FROM invalidations WHERE kind='snapshot' AND id=?", (snapshot_id,)).fetchone(), '旧快照已撤回')
    require(not old.get('is_fixture') and old.get('quality_gate') != 'quarantined', '旧快照是样本或隔离数据')
    ref = old['raw']
    path = inside(folder, ref['relative_path'])
    require(file_hash(path) == ref['sha256'], '旧快照原文哈希不匹配')
    items = []
    for r in old['records']:
        mappings = {m['field']: m['locator'] for m in r['field_mappings']}
        item = {'term': r['title_raw'], 'term_pointer': mappings['title_raw']}
        # Source fields, not normalized heat strings, remain authoritative.
        raw = read(path)
        if 'heat.raw_value' in mappings:
            item.update(raw_value=pointer(raw, mappings['heat.raw_value']), metric_pointer=mappings['heat.raw_value'], metric_name=r['heat']['metric_name'], unit=r['heat']['unit'])
        if r['rank']['value']:
            item.update(rank=r['rank']['value'], rank_pointer=mappings['rank.raw'])
        items.append(item)
    payload = {'snapshot_id': snapshot_id, 'source_id': old['source_id'], 'source_family_id': old['upstream_family_id'],
               'platform': '旧热点手工线索', 'signal_type': 'manual_lead', 'source_url': None, 'source_absence_reason': '旧手工快照没有可核验来源URL',
               'fetched_at': old['fetched_at'], 'source_updated_at': old.get('source_updated_at'),
               'raw_ref': {'path': str(path.relative_to(root)), 'sha256': ref['sha256']}, 'items': items,
               'allow_empty': old['status'] == 'empty_valid', 'truncated': old['coverage'].get('truncated')}
    # No fabricated platform attribution: the legacy schema supplies no verified URL.
    return import_file(root, payload, clock)


def show(root, report_id=None, object_type=None, clock=utcnow):
    if report_id:
        data = state(root)
        require(report_id in data['reports'], '未知报告ID')
        result = copy.deepcopy(data['reports'][report_id])
        from .discovery import report_cards
        current = report_cards(root, data, rows(root, data, clock), clock)
        allowed = {c['card_id'] for c in current['cards']}
        result['cards'] = [c for c in result.get('cards', []) if c['card_id'] in allowed]
        result['summary'] = result['cards'][:12]
        result['historical_report'] = True
        result['warning'] = '这是生成时的不可变报告，当前时效请使用 radar show 不带 report-id'
    else:
        result = make_report(root, clock=clock)
    if object_type:
        require(object_type in OBJECTS, '未知对象分类')
        result['rows'] = [r for r in result['rows'] if r['classification']['object_type'] == object_type]
        result['filtered_summary'] = [c for c in result.get('cards', []) if c['classification']['object_type'] == object_type][:12]
        # Keep the saved summary order: index-based favorites always target it.
    return result


def review(root, payload, clock=utcnow):
    """Version-bound classification review. Does not upgrade heat or merge identities."""
    data = state(root)
    kid = payload.get('keyword_id')
    require(kid in data['keywords'], '未知词ID')
    keyword = data['keywords'][kid]
    require(payload.get('input_hash') == digest(keyword), '审核输入已变化，请重新inspect')
    require(payload.get('executor') and payload.get('evidence') and payload.get('method') in ('human', 'model'), '缺审核人、依据或方法')
    classification = payload.get('classification', {})
    require(classification.get('object_type') in OBJECTS, '对象类型无效')
    require(classification.get('historical_relevance') in ('明确历史对象', '可研究的文化/地理线索', '待消歧', '无关'), '历史相关性无效')
    require(classification.get('identity_status') in ('UNRESOLVED', 'VERIFIED_ENTITY', 'NON_HISTORICAL', 'NEEDS_REVIEW'), '身份状态无效')
    require(isinstance(classification.get('context'), list) and classification['context'], '缺当前语境')
    old_version = copy.deepcopy(keyword)
    if classification['identity_status'] == 'VERIFIED_ENTITY':
        entity = payload.get('entity')
        require(payload['method'] == 'human' and isinstance(entity, dict), '实体确认须真实人工来源核查；模型标注不等于独立事实证据')
        require(all(entity.get(k) for k in ('standard_name', 'object_type', 'era_region', 'sources')), '实体缺标准名、类型、时代地域或来源')
        require(isinstance(entity['sources'], list) and all(isinstance(s, dict) and s.get('url', '').startswith('https://') and s.get('locator') for s in entity['sources']), '实体来源须含链接和定位')
        # A candidate gets its own identity; aliases never cause automatic merging.
        eid = 'ENTITY-' + digest([kid, entity])[:24]
        data['entities'][eid] = {**entity, 'entity_id': eid, 'disambiguation_status': 'VERIFIED_ENTITY', 'review_input_hash': payload['input_hash']}
        keyword['entity_candidates'] = [eid]
    require(not (classification['historical_relevance'] == '明确历史对象' and classification['identity_status'] != 'VERIFIED_ENTITY'), '待消歧身份不能标已确认历史对象')
    keyword['classification'] = {**classification, 'method': payload['method'], 'version': VERSION, 'basis': payload['evidence']}
    data['reviews'].append({**payload, 'target': kid, 'previous_version': old_version, 'at': clock().isoformat(), 'scope': '词条分类与指定实体；不证明独立热度，不授权采用'})
    save(root, data)
    return make_report(root, {'mode': 'review', 'keyword_id': kid}, clock)


def import_csv(root, path, metadata, clock=utcnow):
    """Explicit column mapping, never infer units or capture time from a filename."""
    with Path(path).open(encoding='utf-8-sig', newline='') as handle:
        source_rows = list(csv.DictReader(handle))
    require(len(source_rows) <= 1000, 'CSV最多1000条')
    mapping = metadata.get('columns', {})
    require(mapping.get('term'), 'CSV需columns.term列映射')
    items = []
    for i, row in enumerate(source_rows):
        item = {}
        for target, source in mapping.items():
            require(target in ('term', 'raw_value') and source in row, 'CSV只映射term/raw_value；排名须先保留原文类型再JSON导入')
            item[target] = row[source]
            item['term_pointer' if target == 'term' else 'metric_pointer'] = f'/items/{i}/' + source.replace('~', '~0').replace('/', '~1')
        item.update(metric_name=metadata.get('metric_name'), unit=metadata.get('unit'))
        items.append(item)
    payload = {k: v for k, v in metadata.items() if k not in ('columns', 'metric_name', 'unit')}
    payload.update(raw={'items': source_rows}, items=items)
    return import_file(root, payload, clock)


def trend(data, keyword_id):
    """Only compare two real, known-source-time observations with identical semantics."""
    points = []
    seen = set()
    for obs in data['observations'].values():
        if obs['keyword_id'] != keyword_id:
            continue
        snap = data['snapshots'][obs['snapshot_id']]
        semantics = ('source_id', 'signal_type', 'region', 'language', 'device', 'window_seconds', 'aggregation', 'parser_version')
        if not snap['evidence_verified'] or not snap.get('source_updated_at') or any(snap.get(k) is None for k in semantics):
            continue
        key = tuple(snap[k] for k in semantics) + (obs['exact_term'], obs['metric_name'], obs['unit'])
        version = (key, snap['source_updated_at'])
        if version in seen:
            continue
        seen.add(version)
        points.append({'key': key, 'at': snap['source_updated_at'], 'observation_id': obs['observation_id'],
                       'window_start': snap['window_start'], 'window_end': snap['window_end'],
                       'value': obs['parsed_value'] if obs['metric_name'] and obs['unit'] else None, 'rank': obs['rank']})
    points.sort(key=lambda p: timestamp(p['at']))
    unknown = {'status': 'N/A', 'reason': '不足两个完整同口径、不同源更新时间的观测；不外推历史', 'points': points}
    if len(points) < 2 or points[-2]['key'] != points[-1]['key']:
        return unknown
    a, b = points[-2:]
    if a['value'] is None or b['value'] is None:
        if a['rank'] is not None and b['rank'] is not None:
            return {'status': 'RANK_CHANGE', 'rank_up': a['rank']-b['rank'], 'points': [a, b], 'growth_percent': None}
        return unknown
    initial, latest = Decimal(a['value']), Decimal(b['value'])
    return {'status': 'COMPARABLE_METRIC', 'points': [a, b], 'delta': str(latest-initial),
            'growth_percent': str((latest-initial)/initial*100) if initial else None,
            'note': '零基数增长率N/A；仅该来源该指标，不表示搜索量或全网增长'}
