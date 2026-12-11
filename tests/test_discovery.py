"""V3 synthetic contracts. These are not live App or human fact acceptance."""
import copy
from datetime import timedelta
import pytest
from history_workflow import discovery as d, keyword_radar as r
from history_workflow.core import initialize, read, write, WorkflowError, digest, Episode
from history_workflow.coordinator import start, sessions, resolve_episode
from history_workflow.topics import select, save_options
from test_keyword_radar import payload, CLOCK, AT

EVIDENCE = [{'url':'https://example.org/fixture','locator':'test paragraph','excerpt':'合成测试：苏轼的历史身份与史料关系，仅用于软件测试。'}]


def basis():
    return {'object_kind':'historical_person','historical_subject':'苏轼','era_identity':'北宋人物（测试）',
            'relationship_type':'same_object','context_matches':True,'entity_resolved':True,
            'context_evidence':EVIDENCE,'why_account':'具体北宋人物沉浮','scope':'有史料支持的苏轼生平',
            'limitations':'不用于同名现代人和无关段落'}


def account_review(root, kid, **overrides):
    data=r.state(root)
    review={**basis(),'keyword_id':kid,'input_hash':d.binding(root,data,kid),'executor':'fixture-reviewer','method':'human',
            'usage':{'title':'普通人物词','description':'仅涉及此人的段落','plain_keyword':'苏轼','original_topic_permission':'未批准，须核对具体话题语境'},**overrides}
    data.setdefault('account_reviews',{}).setdefault(kid,[]).append(review);r.save(root,data)
    return review


def seed(root, term='苏轼', family='weibo', signal='hot_list', **kw):
    p=payload(term);p.update(source_id='fixture-source',source_family_id=family,platform=family,signal_type=signal,_trusted_adapter=True,**kw)
    data=r.state(root);r.ingest(root,data,p,CLOCK);r.save(root,data)
    kid=next(k for k,v in data['keywords'].items() if v['term']==term)
    return kid


def options():
    return [{'id':str(i),'title':f'故事{i}','summary':'具体故事范围','angle':'人物选择',
             'celebrity_relation':'苏轼（合成）','suspense':'困境变化','sources_boundary':'合成软件测试',
             'fiction_boundary':'仅情景重构','duration_seconds':[900,1800],
             'story':{'storyline_id':f'event-{i}','characters':['苏轼'],'core_event':f'独立事件{i}',
                      'conflict':f'冲突{i}','turning_points':[f'转折{i}'],'outcome':f'结果{i}',
                      'distinctness_note':'独立测试事件'}} for i in range(3)]


def story_cards():
    return [{'option':o,'relationship_type':'same_object','relationship_claim':'该历史对象亲历此事（合成）',
             'relationship_evidence':EVIDENCE,'source_refs':EVIDENCE,'historical_subject':'苏轼',
             'core_conflict':o['suspense'],'outline_summary':o['summary'],'disputes':'争议单独记录',
             'adaptation_boundary':'不改变事件','original_topic_promotion':'NEEDS_CONTENT_REVIEW'} for o in options()]


def research(root):
    return d.begin_research(root, {'term':'苏轼',**basis()})


def submit(root, s, cards):
    return d.import_research(root,s['research_session_id'],{'selected_hash':s['selected_hash'],'base_revision':s['revision'],'cards':cards,'receipts':[]})


def test_DM01_DM12_direct_does_not_call_radar_or_budget(tmp_path,monkeypatch):
    initialize(tmp_path)
    monkeypatch.setattr(r,'refresh',lambda *a,**k:pytest.fail('hot service called'))
    a=start(tmp_path)
    assert a['origin_mode']=='direct_topic' and a['minimum_candidates']==3
    assert a['budget'] is None and a['radar_called'] is False
    assert not r.base(tmp_path).exists()


def test_DM02_DM03_zero_keyword_waits_no_direct_session(tmp_path,monkeypatch):
    initialize(tmp_path)
    calls=[]
    def fake(root):
        calls.append(1);return {'report_id':'test','cards':[],'summary':[]}
    monkeypatch.setattr(r,'refresh',fake)
    result=start(tmp_path,'keyword_to_story')
    assert len(calls)==1 and result['status']=='NO_ELIGIBLE_KEYWORDS'
    assert not sessions(tmp_path)['sessions']
    assert result['episode_id'] is None


def test_DM04_report_card_version_binding(tmp_path,monkeypatch):
    monkeypatch.setattr(r,'utcnow',CLOCK)
    kid=seed(tmp_path);account_review(tmp_path,kid)
    report=r.make_report(tmp_path,clock=CLOCK);card=report['cards'][0]
    s=d.begin_research(tmp_path,{'report_id':report['report_id'],'card_id':card['card_id']})
    assert s['selected']['card']['keyword_version']==card['keyword_version']
    assert s['selected']['observation']['observation_id']==card['source_observation_id']
    with pytest.raises(WorkflowError):d.begin_research(tmp_path,{'report_id':report['report_id'],'card_id':'wrong'})
    data=r.state(tmp_path);data['keywords'][kid]['term']='changed';r.save(tmp_path,data)
    with pytest.raises(WorkflowError):d.begin_research(tmp_path,{'report_id':report['report_id'],'card_id':card['card_id']})


def test_DM05_DM06_DM10_DM11_custom_research_select_and_resume(tmp_path,monkeypatch):
    root=tmp_path/'run';initialize(root,tmp_path/'desktop')
    monkeypatch.setattr(r,'refresh',lambda *a,**k:pytest.fail('custom term scans hot apps'))
    s=research(root)
    assert s['selected']['status']=='USER_SPECIFIED_HEAT_UNVERIFIED' and s['episode_id'] is None
    assert not list(root.glob('EP001*'))
    s=submit(root,s,story_cards());assert s['status']=='READY_FOR_BATCH'
    d.create_batch(root,s['research_session_id'],'stories')
    assert not list(root.glob('EP001*'))
    chosen=select(root,'stories','1');e=Episode(root,chosen['episode'])
    assert e.s['creative_brief']['research_session_id']==s['research_session_id']
    assert (tmp_path/'desktop'/chosen['episode']/'02_音频素材/待导入').is_dir()
    assert e.s['script'] is None and e.s['lock'] is None
    before=e.state_path.read_bytes();start(root)
    another=research(root)
    assert resolve_episode(root).s['episode']==chosen['episode']
    assert e.state_path.read_bytes()==before
    assert read(d.research_path(root,s['research_session_id']))['status']=='PROJECT_CREATED'
    assert another['episode_id'] is None


def test_DM07_DM08_DM09_insufficient_duplicate_and_promotion(tmp_path):
    initialize(tmp_path);s=research(tmp_path)
    cards=story_cards();cards[1]['option']['story']=copy.deepcopy(cards[0]['option']['story'])
    cards[2]['source_refs']=[]
    s=submit(tmp_path,s,cards)
    assert s['status']=='INSUFFICIENT_STORIES'
    assert sum(c['research_status']=='READY' for c in s['cards'])==1
    assert s['cards'][1]['dedup_result']['status']=='REJECTED'
    with pytest.raises(WorkflowError):d.create_batch(tmp_path,s['research_session_id'],'bad')
    cards=story_cards();cards[0]['original_topic_promotion']='APPROVED'
    s=submit(tmp_path,s,cards)
    assert s['cards'][0]['research_status']=='NEEDS_RESEARCH'
    assert not list(tmp_path.glob('EP001*'))


@pytest.mark.parametrize('term', ['明星恋爱','长安汽车','成都交通','人性背叛','同姓关联','博物馆停车','古装演员','西施游戏皮肤'])
def test_V2_unrelated_high_heat_not_recommended(tmp_path,term):
    kid=seed(tmp_path,term)
    result=r.make_report(tmp_path,clock=CLOCK)
    assert result['cards']==[] and result['summary']==[]
    assert len(result['rejections'])==1
    assert result['rows'][0]['evidence_status']=='OBSERVED'


def test_V2_06_13_15_33_positive_A_and_exact_copy(tmp_path):
    kid=seed(tmp_path);account_review(tmp_path,kid)
    report=r.make_report(tmp_path,clock=CLOCK)
    assert len(report['cards'])==1 and report['cards'][0]['section']=='A'
    assert report['cards'][0]['copyable_term']=='苏轼'
    assert report['cards'][0]['usage']['original_topic_permission'].startswith('未批准')
    assert (r.base(tmp_path)/'A_直接观测词.txt').read_text().strip()=='苏轼'
    assert (r.base(tmp_path)/'B_内容关注词.txt').read_text().strip()==''


def test_V2_07_08_10_11_36_B_no_heat_inheritance(tmp_path):
    seed(tmp_path,'苏轼事件解读',signal='content_attention',window_start=(AT-timedelta(days=2)).isoformat(),window_end=AT.isoformat())
    data=r.state(tmp_path);oid=next(iter(data['observations']))
    r.add_term(tmp_path,{'term':'苏轼','term_kind':'ENTITY','derived_from_observation_id':oid,'extraction_pointer':'/items/0/term'},CLOCK)
    kid=next(k for k,v in r.state(tmp_path)['keywords'].items() if v['term']=='苏轼')
    review=account_review(tmp_path,kid,content_signal={'subject_is_primary':True,'basis':'native_recent_attention','observation_id':oid,'evidence':EVIDENCE})
    rep=r.make_report(tmp_path,clock=CLOCK)
    assert rep['cards'][0]['section']=='B' and rep['cards'][0]['raw_value'] is None
    review['content_signal']['subject_is_primary']=False
    data=r.state(tmp_path);data['account_reviews'][kid]=[review];r.save(tmp_path,data)
    rep=r.make_report(tmp_path,clock=CLOCK)
    assert not rep['cards'] and rep['historical_backups']


def test_V2_09_19_20_21_auxiliary_and_personalized_not_A(tmp_path):
    kid=seed(tmp_path,family='baidu');account_review(tmp_path,kid)
    report=r.make_report(tmp_path,clock=CLOCK)
    assert not report['cards'] and report['historical_backups']
    assert report['context']['core_app_status']=='NO_VERIFIED_CORE_APP_COLLECTION'
    kid=seed(tmp_path,'苏轼家事',surface='personalized');account_review(tmp_path,kid)
    assert not r.make_report(tmp_path,clock=CLOCK)['cards']


def test_V2_26_27_28_stale_review_and_missing_usage(tmp_path):
    kid=seed(tmp_path)
    with pytest.raises(WorkflowError):d.review_card(tmp_path,{'keyword_id':kid,'input_hash':d.binding(tmp_path,r.state(tmp_path),kid),'usable':True})
    account_review(tmp_path,kid)
    old=r.make_report(tmp_path,clock=CLOCK)
    data=r.state(tmp_path);data['keywords'][kid]['classification']['context']=['变化'];r.save(tmp_path,data)
    assert not r.show(tmp_path,old['report_id'],clock=CLOCK)['summary']
    assert not r.make_report(tmp_path,clock=CLOCK)['cards']


def test_research_budget_and_forged_batch(tmp_path):
    initialize(tmp_path);s=research(tmp_path)
    receipts=[{'request_id':str(i),'query':'q','tool':'test','at':AT.isoformat(),'result_ref':'fixture'} for i in range(9)]
    with pytest.raises(WorkflowError):d.import_research(tmp_path,s['research_session_id'],{'selected_hash':s['selected_hash'],'base_revision':0,'cards':[],'receipts':receipts})
    with pytest.raises(WorkflowError):save_options(tmp_path,{'id':'bad','origin_mode':'keyword_to_story','options':options()})


def test_app_two_routes_execute_bounded_and_cached(tmp_path):
    from history_workflow.app_discovery import discover
    data=r.state(tmp_path);calls=[]
    def runner(args):calls.append(args);return {'code':0,'stdout':'[{"title":"合成结果"}]','stderr':''}
    results=discover(tmp_path,data,CLOCK,runner)
    assert len(calls)==4 and {x['route'] for x in results}=={'board','vertical'}
    assert all(x['status']=='LEADS_ONLY' for x in results)
    again=discover(tmp_path,data,CLOCK,runner)
    assert len(calls)==4 and all(x['cache'] for x in again)
    assert not data['keywords']  # Unverified App responses are not fabricated hot terms.


def test_missing_usage_old_approved_flags_and_topic_transfer_blocked(tmp_path):
    kid=seed(tmp_path);account_review(tmp_path,kid)
    data=r.state(tmp_path)
    data['account_reviews'][kid][-1]['usage']={'plain_keyword':'苏轼'}
    data['keywords'][kid]['usable']=True
    # Even a refreshed input hash cannot replace the usage gate.
    data['account_reviews'][kid][-1]['input_hash']=d.binding(tmp_path,data,kid)
    r.save(tmp_path,data)
    assert not r.make_report(tmp_path,clock=CLOCK)['cards']
    data['account_reviews'][kid][-1]['usage']={'title':'t','description':'d','plain_keyword':'苏轼','original_topic_permission':'pending','verified_topic':{'platform':'douyin','id':'copied-weibo-id'}}
    r.save(tmp_path,data)
    assert not r.make_report(tmp_path,clock=CLOCK)['cards']


def test_old_video_and_nonprimary_content_do_not_qualify(tmp_path):
    seed(tmp_path,'苏轼内容',signal='content_attention',window_start=(AT-timedelta(days=40)).isoformat(),window_end=(AT-timedelta(days=32)).isoformat())
    oid=next(iter(r.state(tmp_path)['observations']))
    r.add_term(tmp_path,{'term':'苏轼','term_kind':'ENTITY','derived_from_observation_id':oid,'extraction_pointer':'/items/0/term'},CLOCK)
    kid=next(k for k,v in r.state(tmp_path)['keywords'].items() if v['term']=='苏轼')
    account_review(tmp_path,kid,content_signal={'subject_is_primary':True,'basis':'native_recent_attention','observation_id':oid,'evidence':EVIDENCE})
    report=r.make_report(tmp_path,clock=CLOCK)
    assert not report['cards'] and report['historical_backups']


def test_selected_origin_tamper_and_history_repeat_blocked(tmp_path):
    initialize(tmp_path);s=research(tmp_path);s=submit(tmp_path,s,story_cards())
    d.create_batch(tmp_path,s['research_session_id'],'good')
    path=tmp_path/'01_选题库/候选批次/good.json';batch=read(path)
    batch['keyword_research_origin']['term']='篡改'
    write(path,batch)
    with pytest.raises(WorkflowError):select(tmp_path,'good','0')
    assert not list(tmp_path.glob('EP001*'))


def test_source_verification_requires_current_human_record(tmp_path):
    p=payload('苏轼');p.update(source_family_id='weibo',source_url='https://weibo.com/example')
    r.import_file(tmp_path,p,CLOCK);data=r.state(tmp_path);sid=next(iter(data['snapshots']));snap=data['snapshots'][sid]
    invalid={'snapshot_id':sid,'input_hash':digest(snap),'method':'model','executor':'test','evidence':EVIDENCE,'scope':'test','metric_semantics':'test','surface':'board'}
    with pytest.raises(WorkflowError):d.review_source(tmp_path,invalid)
    invalid.update(method='human',input_hash='wrong')
    with pytest.raises(WorkflowError):d.review_source(tmp_path,invalid)
    assert not d.verified_signal(r.state(tmp_path),snap)
