"""Synthetic deterministic tests, not live-source or human gold-set acceptance."""
import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from history_workflow import keyword_radar as radar
from history_workflow.core import WorkflowError, write, read, digest, initialize
from history_workflow.coordinator import start

AT = datetime(2026, 11, 3, 8, tzinfo=timezone.utc)
CLOCK = lambda: AT


def payload(term='博物馆文物展', value='0'):
    return {'source_id': 'manual', 'source_family_id': 'baidu', 'platform': '百度',
            'source_url': radar.URL, 'signal_type': 'hot_list', 'fetched_at': AT.isoformat(),
            'source_updated_at': AT.isoformat(), 'raw': {'items': [{'term': term, 'value': value}]},
            'items': [{'term': term, 'term_pointer': '/items/0/term', 'raw_value': value,
                       'metric_pointer': '/items/0/value', 'metric_name': '热搜指数', 'unit': '指数'}]}


def enabled(root):
    cfg = copy.deepcopy(radar.DEFAULT)
    cfg['sources'][0]['enabled'] = True
    write(root / '00_项目配置/热门词条雷达配置.json', cfg)


def html(term='博物馆文物展', at=AT):
    data = {'data': {'cards': [{'component': 'hotList', 'typeName': 'realtime',
            'content': [{'word': term, 'hotScore': '0', 'index': 0, 'isTop': True}],
            'updateTime': str(int(at.timestamp()))}]}}
    return '<!--s-data:' + json.dumps(data) + '-->'


def test_import_idempotent_raw_preserved_and_zero_distinct(tmp_path):
    p = payload()
    radar.import_file(tmp_path, p, CLOCK)
    radar.import_file(tmp_path, p, CLOCK)
    s = radar.state(tmp_path)
    assert len(s['observations']) == len(s['snapshots']) == 1
    o = next(iter(s['observations'].values()))
    assert o['raw_value'] == '0' and o['parsed_value'] == '0' and o['rank'] is None
    assert radar.rows(tmp_path, s, CLOCK)[0]['evidence_status'] == 'UNKNOWN'
    snap = next(iter(s['snapshots'].values()))
    assert radar.raw_content(tmp_path, snap) == p['raw']


@pytest.mark.parametrize('mutation', ['metric', 'term', 'rank', 'future', 'naive', 'empty', 'trust'])
def test_bad_inputs_never_write_authority(tmp_path, mutation):
    p = payload()
    if mutation == 'metric': p['items'][0]['raw_value'] = '999'
    if mutation == 'term': p['items'][0]['term'] = '虚构'
    if mutation == 'rank': p['items'][0].update(rank=1, rank_pointer='/items/0/value')
    if mutation == 'future': p['fetched_at'] = (AT + timedelta(seconds=1)).isoformat()
    if mutation == 'naive': p['fetched_at'] = '2026-11-03T08:00:00'
    if mutation == 'empty': p['items'] = []
    if mutation == 'trust': p['_trusted_adapter'] = True
    with pytest.raises(WorkflowError): radar.import_file(tmp_path, p, CLOCK)
    assert not (radar.base(tmp_path) / 'state.json').exists()


def test_empty_requires_explicit_protocol(tmp_path):
    p = payload(); p.update(items=[], allow_empty=True)
    radar.import_file(tmp_path, p, CLOCK)
    assert next(iter(radar.state(tmp_path)['snapshots'].values()))['status'] == 'EMPTY_VALID'


def test_real_adapter_mapping_cache_and_operation_id(tmp_path):
    enabled(tmp_path)
    calls = []
    def fetch(limit):
        calls.append(limit)
        return html(), {'status': 200}
    a = radar.refresh(tmp_path, 'a', CLOCK, fetch)
    b = radar.refresh(tmp_path, 'b', lambda: AT + timedelta(minutes=5), fetch)
    again = radar.refresh(tmp_path, 'a', CLOCK, fetch)
    assert again['report_id'] == a['report_id'] and len(calls) == 1
    assert b['context']['coverage'][0]['status'] == 'CACHE'
    r = b['rows'][0]
    assert r['observed_at'] == AT.isoformat() and r['evidence_status'] == 'OBSERVED'
    assert r['rank'] is None and r['list_position'] == 1
    assert a['context']['status'] == 'PARTIAL'  # Douyin missing coverage is visible.


def test_response_failure_saved_and_retry_rate_limited(tmp_path):
    enabled(tmp_path)
    a = radar.refresh(tmp_path, 'a', CLOCK, lambda _: ('<html>captcha</html>', {'status': 200}))
    assert a['context']['coverage'][0]['status'] == 'FAILED'
    ref = a['context']['coverage'][0]['response_raw']
    assert read(tmp_path / ref['path'])['html'] == '<html>captcha</html>'
    b = radar.refresh(tmp_path, 'b', CLOCK, lambda _: pytest.fail('must not retry'))
    assert b['context']['coverage'][0]['status'] == 'RATE_LIMITED'
    assert not radar.state(tmp_path)['snapshots']


def test_no_response_does_not_fabricate_raw(tmp_path):
    enabled(tmp_path)
    def failed(_): raise TimeoutError('timeout')
    r = radar.refresh(tmp_path, clock=CLOCK, fetcher=failed)
    assert r['context']['coverage'][0]['response_raw'] is None
    assert r['context']['coverage'][0]['absence_reason']


def test_derived_has_no_heat_and_expires_with_parent(tmp_path):
    enabled(tmp_path)
    radar.refresh(tmp_path, clock=CLOCK, fetcher=lambda _: (html(), {}))
    oid = next(iter(radar.state(tmp_path)['observations']))
    p = {'term': '文物', 'term_kind': 'ENTITY', 'derived_from_observation_id': oid,
         'extraction_pointer': '/data/cards/0/content/0/word'}
    r = radar.add_term(tmp_path, p, CLOCK)
    entity = next(x for x in r['rows'] if x['term_kind'] == 'ENTITY')
    assert entity['raw_value'] is None and entity['rank'] is None
    assert entity['evidence_status'] == 'DERIVED_CONTEXT'
    later = radar.rows(tmp_path, radar.state(tmp_path), lambda: AT + timedelta(hours=4))
    assert all(x['freshness'] == 'STALE' for x in later)
    assert not any(x['evidence_status'] == 'OBSERVED' for x in later)
    with pytest.raises(WorkflowError): radar.add_term(tmp_path, {**p, 'raw_value': 99}, CLOCK)


def test_unknown_source_time_not_invented(tmp_path):
    p = payload(); p.update(source_updated_at=None, _trusted_adapter=True)
    d = radar.state(tmp_path); radar.ingest(tmp_path, d, p, CLOCK); radar.save(tmp_path, d)
    r = radar.rows(tmp_path, d, CLOCK)[0]
    assert r['source_updated_at'] is None and r['freshness'] == 'SOURCE_TIME_UNKNOWN'


def test_missing_evidence_revokes_display_heat(tmp_path):
    enabled(tmp_path)
    r = radar.refresh(tmp_path, clock=CLOCK, fetcher=lambda _: (html(), {}))
    snap = radar.state(tmp_path)['snapshots'][r['rows'][0]['snapshot_id']]
    (tmp_path / snap['raw']['path']).unlink()
    assert radar.rows(tmp_path, radar.state(tmp_path), CLOCK)[0]['evidence_status'] == 'UNKNOWN'


def test_report_favorite_stable_and_csv_safe(tmp_path):
    initialize(tmp_path / 'runtime', tmp_path / 'desktop')
    root = tmp_path / 'runtime'
    r = radar.import_file(root, payload('=HYPERLINK("bad")'), CLOCK)
    original = copy.deepcopy(r)
    radar.favorite(root, r['report_id'], keyword_id=r['rows'][0]['keyword_id'], reason='待研究', clock=CLOCK)
    assert radar.state(root)['reports'][r['report_id']] == original
    assert radar.state(root)['favorites'][r['rows'][0]['keyword_id']]['enabled']
    assert 'HYPERLINK' not in (tmp_path / 'desktop/01_选题库/热门词条库/词条总表.csv').read_text()
    assert r['summary'] == []  # Raw formula-like lead is audit only, not a recommendation.
    with pytest.raises(WorkflowError): radar.favorite(root, 'wrong', index=1)
    assert not [p for p in root.glob('EP*') if p.name != 'EP000_模板']


def test_start_failure_still_produces_research_task(tmp_path, monkeypatch):
    initialize(tmp_path)
    monkeypatch.setattr(radar, 'refresh', lambda _: pytest.fail('direct start must never call radar'))
    r = start(tmp_path)
    assert r['minimum_candidates'] == 3 and r['radar_called'] is False
    assert not [p for p in tmp_path.glob('EP*') if p.name != 'EP000_模板']


def test_classification_review_stale_and_model_identity_blocked(tmp_path):
    r = radar.import_file(tmp_path, payload('西施'), CLOCK)
    kid = r['rows'][0]['keyword_id']; detail = radar.inspect(tmp_path, kid)
    p = {'keyword_id': kid, 'input_hash': detail['input_hash'], 'executor': 'test', 'method': 'model', 'evidence': 'fixture only',
         'classification': {'object_type': '人物', 'historical_relevance': '明确历史对象', 'context': ['未知'], 'identity_status': 'VERIFIED_ENTITY'}}
    with pytest.raises(WorkflowError): radar.review(tmp_path, p, CLOCK)
    p['classification'].update(historical_relevance='待消歧', identity_status='NEEDS_REVIEW')
    radar.review(tmp_path, p, CLOCK)
    with pytest.raises(WorkflowError): radar.review(tmp_path, p, CLOCK)
    assert not radar.state(tmp_path)['entities']


def test_truncation_and_all_rows_validated(tmp_path):
    p = payload(); p['raw'] = {'items': [{'term': str(i), 'value': '1'} for i in range(51)]}
    p['items'] = [{'term': str(i), 'term_pointer': f'/items/{i}/term'} for i in range(51)]
    radar.import_file(tmp_path, p, CLOCK)
    d = radar.state(tmp_path)
    assert len(d['observations']) == 50
    assert next(iter(d['snapshots'].values()))['coverage']['truncated']
    p['items'][50]['term'] = 'wrong'
    with pytest.raises(WorkflowError): radar.import_file(tmp_path, p, CLOCK)


def test_snapshot_id_collision_rejected(tmp_path):
    p = payload(); p['snapshot_id'] = 'same'
    radar.import_file(tmp_path, p, CLOCK)
    p['raw']['unmapped'] = 'changed'
    with pytest.raises(WorkflowError): radar.import_file(tmp_path, p, CLOCK)


def test_csv_mapping_and_topic_not_hot(tmp_path):
    p = tmp_path / 'input.csv'; p.write_text('词,指数\n西施,0\n', encoding='utf-8')
    meta = {k:v for k,v in payload().items() if k not in ('items','raw')}
    meta.update(columns={'term':'词','raw_value':'指数'}, metric_name='热搜指数', unit='指数')
    r = radar.import_csv(tmp_path,p,meta,CLOCK)
    assert r['rows'][0]['raw_value'] == '0'
    r = radar.add_term(tmp_path, {'term':'#西施', 'term_kind':'TOPIC', 'topic_id':'test-id', 'topic_url':'https://example.org/topic', 'platform':'test'}, CLOCK)
    row = next(x for x in r['rows'] if x['term_kind']=='TOPIC')
    assert row['evidence_status']=='UNKNOWN' and row['raw_value'] is None


def test_trend_same_semantics_zero_and_cache_not_growth(tmp_path):
    d = radar.state(tmp_path)
    p = payload();p.update(_trusted_adapter=True, region='CN', language='zh', device='all', window_seconds=86400, aggregation='rolling',parser_version='test/1')
    radar.ingest(tmp_path,d,p,CLOCK)
    kid=next(iter(d['keywords']))
    p['fetched_at']=(AT+timedelta(minutes=30)).isoformat()
    radar.ingest(tmp_path,d,p,lambda:AT+timedelta(minutes=30))
    assert radar.trend(d,kid)['status']=='N/A'  # same source timestamp
    p['fetched_at']=(AT+timedelta(hours=1)).isoformat();p['source_updated_at']=p['fetched_at']
    p['items'][0]['raw_value']='10';p['raw']['items'][0]['value']='10'
    radar.ingest(tmp_path,d,p,lambda:AT+timedelta(hours=1))
    t=radar.trend(d,kid)
    assert t['delta']=='10' and t['growth_percent'] is None
    p['fetched_at']=(AT+timedelta(hours=2)).isoformat();p['source_updated_at']=p['fetched_at'];p['window_seconds']=604800
    radar.ingest(tmp_path,d,p,lambda:AT+timedelta(hours=2))
    assert radar.trend(d,kid)['status']=='N/A'


def test_legacy_bridge_preserves_id_raw_and_database(tmp_path):
    import hashlib,sqlite3
    folder=tmp_path/'01_选题库/热点中心/production'
    path=folder/'00_原始快照/raw.json';write(path, {'items':[{'title':'西施','heat':'12'}]})
    raw_hash=hashlib.sha256(path.read_bytes()).hexdigest()
    old={'snapshot_id':'SNAP-old','source_id':'manual_import','upstream_family_id':'manual_unverified',
         'fetched_at':AT.isoformat(),'source_updated_at':None,'quality_gate':'needs_review','status':'valid',
         'raw':{'relative_path':'00_原始快照/raw.json','sha256':raw_hash},'coverage':{},
         'records':[{'title_raw':'西施','rank':{'value':None},'heat':{'metric_name':None,'unit':None},
                     'field_mappings':[{'field':'title_raw','locator':'/items/0/title'},{'field':'heat.raw_value','locator':'/items/0/heat'}]}]}
    canonical=json.dumps(old,ensure_ascii=False,sort_keys=True,separators=(',',':'))
    dbpath=folder/'01_规范化数据/hotspots.sqlite';dbpath.parent.mkdir(parents=True)
    with sqlite3.connect(dbpath) as db:
        db.execute('CREATE TABLE documents(kind,id,version,body,hash)')
        db.execute('CREATE TABLE invalidations(kind,id)')
        db.execute('INSERT INTO documents VALUES(?,?,?,?,?)',('snapshot','SNAP-old',1,canonical,hashlib.sha256(canonical.encode()).hexdigest()))
    before=dbpath.read_bytes()
    radar.import_hotspot(tmp_path,'SNAP-old',CLOCK)
    d=radar.state(tmp_path)
    assert 'SNAP-old' in d['snapshots'] and dbpath.read_bytes()==before
    assert len(list((folder/'00_原始快照').iterdir()))==1
    assert next(iter(d['snapshots'].values()))['source_url'] is None
    assert radar.rows(tmp_path,d,CLOCK)[0]['evidence_status']=='UNKNOWN'


def test_expansion_parent_does_not_become_entity(tmp_path):
    r=radar.import_file(tmp_path,payload(),CLOCK)
    oid=next(iter(radar.state(tmp_path)['observations']))
    r=radar.add_term(tmp_path,{'term':'为何如此','term_kind':'EXPANSION','derived_from_observation_id':oid},CLOCK)
    row=next(x for x in r['rows'] if x['term_kind']=='EXPANSION')
    assert row['evidence_status']=='EXPANSION' and row['raw_value'] is None
