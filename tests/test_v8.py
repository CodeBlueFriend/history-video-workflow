"""Synthetic V8 contracts. None of these fixtures are human or historical reviews."""
import copy
import json
from datetime import datetime,timedelta,timezone
from pathlib import Path
import pytest
from history_workflow.core import initialize, read, write, new_episode, Episode, digest, WorkflowError, effective, file_hash
from history_workflow.migration import upgrade
from history_workflow import timing, library, playback, narration
from history_workflow.coordinator import start,next_action
from history_workflow.topics import validate_options,save_options,select
from test_workflow import wav, ep, lock

@pytest.fixture
def root(tmp_path):
    p=tmp_path/'runtime';initialize(p,tmp_path/'desktop');upgrade(p);return p


def story(n):return {'storyline_id':n,'core_event':f'合成事件{n}甲','outcome':f'结局{n}','characters':[f'人物{n}'],'conflict':f'冲突{n}','turning_points':[f'转折{n}'],'ending':f'结局{n}','main_characters':[f'人物{n}'],'period':f'时代{n}','distinctness_note':'合成测试各事件不同'}


def candidate(n='a',direction='FOLK_CASE_STORY',subtype='CASE'):
    return {'id':n,'title':n+'合成故事','summary':'合成范围','angle':'合成角度','suspense':'合成问题','sources_boundary':'合成非史实','fiction_boundary':'仅测试','duration_seconds':[900,2400],'story':story(n),'story_direction':direction,'story_subtype':subtype,'case_id':'CASE-'+n.upper(),'capacity_evidence':'合成审核','evidence_gaps':[],'celebrity_relation':'有据合成身份','version_source':'合成版本','veracity_type':'LEGEND'}


def calibrated_state():
    from history_workflow.minimax import DEFAULT
    cfg=copy.deepcopy(DEFAULT);cfg['readings']={}
    text='字'*5940
    c={'rate':220,'rate_range':[220,220],'hash':'synthetic-profile','readings':{},'minimax_config':cfg,'settings':{'model':cfg['model'],'voice':'synthetic','speed':1,'emotion':'auto','pause_policy':'sample','segmentation':'paragraphs'}}
    c.pop('hash'); c['hash']=digest(c)
    return {'episode':'EP999_test','timing_contract_version':1,'range':[1800,2400],'script':{'text':text,'paragraphs':[{'id':'P001','text':text}]},'timing_calibration':c,'timing_policy':{'playback_rate':.9,'trim_seconds':0,'net_visual_seconds':0},'editing_defaults':{},'cover_plan':{},'assets':{},'audio_tasks':[]}


def test_migration_old_episode_untouched(tmp_path):
    initialize(tmp_path);name=new_episode(tmp_path,'旧集')['episode'];p=Episode(tmp_path,name).state_path;b=p.read_bytes()
    upgrade(tmp_path);assert p.read_bytes()==b
    assert upgrade(tmp_path)['reused']
    assert Episode(tmp_path,new_episode(tmp_path,'新集')['episode']).s['timing_contract_version']==1


def test_menu_and_direction_no_radar(root,monkeypatch):
    monkeypatch.setattr('history_workflow.keyword_radar.refresh',lambda *a:pytest.fail('radar called'))
    before=list(root.glob('EP*'));assert start(root)['phase']=='AWAITING_DIRECTION'
    assert len(start(root)['choices'])==2
    a=start(root,'direct_topic', '2','CASE');assert a['story_direction']=='FOLK_CASE_STORY' and a['story_subtype']=='CASE'
    assert a['candidate_count']==0 and a['gap']==3 and list(root.glob('EP*'))==before
    assert start(root,'direct_topic')['story_direction']=='HISTORICAL_FIGURE'


def test_case_and_folk_validation():
    c=candidate();c.pop('celebrity_relation');validate_options({'id':'x','story_direction':'FOLK_CASE_STORY','options':[c]},1)
    with pytest.raises(WorkflowError):validate_options({'id':'x','story_direction':'HISTORICAL_FIGURE','options':[c]},1)
    c=candidate(subtype='FOLK_STORY');c.pop('version_source')
    with pytest.raises(WorkflowError):validate_options({'id':'x','story_direction':'FOLK_CASE_STORY','options':[c]},1)
    with pytest.raises(WorkflowError):validate_options({'id':'x','story_direction':'FOLK_CASE_STORY','options':[candidate(),candidate('b')]})


def test_actual_bundle_hashes_and_readonly_queries(root):
    bundle=Path(__file__).resolve().parents[1]/'incoming/handoff_v8_20261110'
    result=library.import_bundle(root,bundle);assert result['cases']==12
    p=library.location(root);before=p.read_bytes()
    assert library.query(root,'case','杨乃武')
    assert library.inventory(root)['ready_count']==0
    assert p.read_bytes()==before
    assert library.import_bundle(root,bundle)['cases']==12
    assert len(library.query(root,'case'))==12


def test_versioned_documents_and_image_rights(root):
    doc={'title':'合成原文','collection_id':'SYNTHETIC','locator':'一页','edition':'1','origin_group':'same-text','access':'OPENED_TEXT','rights':{k:{'status':'UNKNOWN'} for k in ('research_copy','project_share','public_image','public_quote')}}
    a=library.import_record(root,{'kind':'document','id':'DOC1','data':doc})
    with pytest.raises(WorkflowError):library.assert_public_image(root,{'id':'DOC1','revision':a['revision']})
    doc['title']='校录改版';b=library.import_record(root,{'kind':'document','id':'DOC1','data':doc})
    assert a['revision']!=b['revision'];assert library.query(root,'document',revision=a['revision'])[0]['data']['title']=='合成原文'
    assert library.query(root,'document')[0]['revision']==b['revision']


def test_replenishment_budget_and_resume(root):
    a=library.replenish(root,{'scope':'宋代田宅','budget':2});b=library.replenish(root,{'scope':'宋代田宅'})
    assert a['operation_id']==b['operation_id'] and b['reused']
    r={**a,'state':'FAILED','requests_used':1,'cursor':'页2','stop_reason':'synthetic timeout','evidence':['synthetic receipt']}
    library.replenish_import(root,r)
    assert library.replenish(root,{'scope':'宋代田宅'})['cursor']=='页2'
    assert library.replenish_import(root,r)['reused']
    with pytest.raises(WorkflowError):library.replenish_import(root,{**r,'requests_used':3})


def test_shared_duration_budget_count_and_projection():
    from history_workflow.budget import preflight,DEFAULTS
    s=calibrated_state();e=timing.estimate_state(s);b=preflight(s,DEFAULTS)
    assert e['video_seconds']==pytest.approx(1800)
    assert b['estimated_video_seconds']==e['video_seconds'] and b['timing_plan_hash']==e['timing_plan_hash']
    synth=e['synthesis_hash'];s['timing_policy']['playback_rate']=1
    e2=timing.estimate_state(s);assert e2['video_seconds']==1620 and e2['synthesis_hash']==synth and e2['projection_hash']!=e['projection_hash']
    assert timing.project(600,{'playback_rate':.9,'trim_seconds':60,'net_visual_seconds':10})==610


def test_long_target_short_text_blocked():
    s=calibrated_state();s['script']['text']='字'*2000;s['script']['paragraphs'][0]['text']=s['script']['text']
    assert not timing.estimate_state(s)['in_range']
    s['timing_calibration']['rate_range']=[100,400]
    s['timing_calibration']['hash']=digest({k:v for k,v in s['timing_calibration'].items() if k!='hash'})
    assert not timing.estimate_state(s)['in_range']
    assert s['range']==[1800,2400]


def test_digit_reading_transform():
    from history_workflow.minimax import transform,DEFAULT
    with pytest.raises(WorkflowError):effective('公元208年API')
    cfg={**DEFAULT,'readings':{'208':'二百零八','API':'接口'}}
    rows=transform({'paragraphs':[{'id':'P1','text':'公元208年API'}]},cfg,{})
    assert rows[0]['spoken']=='公元二百零八年接口'
    assert rows[0]['original']=='公元208年API'
    assert effective(rows[0]['spoken'])==9


def test_calibration_requires_real_files_and_review(root,tmp_path):
    e=Episode(root,new_episode(root,'校准')['episode'])
    settings=calibrated_state()['timing_calibration']['settings']
    data={'settings':settings,'settings_confirmed':True,'evidence':'synthetic only','samples':[{'file':str(wav(tmp_path/'a.wav',60)),'text':'字'*220},{'file':str(wav(tmp_path/'b.wav',60)),'text':'字'*220}]}
    with pytest.raises(WorkflowError,match='试听|听感'):timing.calibrate(e,data)
    for row in data['samples']:row['review']={'reviewer':'SYNTHETIC','text_matches':True,'listened':True,'evidence':'SYNTHETIC NOT HUMAN'}
    c=timing.calibrate(e,data);assert c['rate']==220
    assert timing.calibrate(e,data)['reused']
    data['settings']['voice']='different';assert timing.calibrate(e,data)['hash']!=c['hash']


def test_paragraph_change_invalidates_map(root):
    e=Episode(root,new_episode(root,'说书')['episode']);text='主题。'+narration.PROFILE['greeting']+'人物行动。'
    e.s['script']={'text':text,'paragraphs':[{'id':'P001','text':text}]};e.s['writing_rules']['closing']={}
    # Pre-v13 snapshots have neither chapter assignments nor a derived reverse index.
    e.s['writing_rules'].pop('story_editor')
    e.s['claims']={'C001':{}};e.s['sources']={'SRC001':{}}
    data={'script_hash':digest(text),'profile_hash':digest(e.s['narration_profile']),'paragraphs':[{'id':'P001','text_hash':digest(text),'nature':'ALLEGATION','claims':['C001'],'sources':['SRC001'],'qualifications':['仅为指控']}]}
    e.s['paragraph_evidence']=data;narration.validate_map(e)
    e.s['script']['paragraphs'][0]['text']+='修改'
    with pytest.raises(WorkflowError,match='段落'):narration.validate_map(e)


def test_next_readonly_and_runner_external_wait(root):
    from history_workflow.runner import run
    e=Episode(root,new_episode(root,'等待资料')['episode']);before=e.state_path.read_bytes()
    assert next_action(root,e.s['episode'])['run_state']=='WAITING_EXTERNAL'
    assert run(root,e.s['episode'])['run_state']=='WAITING_EXTERNAL'
    assert e.state_path.read_bytes()==before and not e.s['assets']


def test_runner_really_delivers_then_waits(ep,tmp_path):
    from history_workflow.runner import run
    initialize(ep.root,tmp_path/'desktop');lock(ep)
    result=run(ep.root,ep.s['episode']);assert result['run_state']=='WAITING_USER'
    assert list((tmp_path/'desktop'/ep.s['episode']/'01_故事文稿/MiniMax配音稿').glob('v*/MiniMax配音稿.txt'))


@pytest.fixture
def ops(root,tmp_path):
    proof=tmp_path/'dashboard.txt';proof.write_text('SYNTHETIC BACKEND DATA')
    playback.metric(root,{'view_metric_key':'douyin-views','platform':'douyin','surface':'creator','definition':'cumulative exact','scope':'post'})
    s=playback.load(root);base=datetime(2026,11,1,tzinfo=timezone.utc)
    for i,d in enumerate(('HISTORICAL_FIGURE','FOLK_CASE_STORY')):
        p={'platform':'douyin','account_key':'test','post_id':str(i),'episode':'EP00'+str(i),'published_at':base.isoformat(),'experiment_id':'test','pair_id':'1','video_seconds':1300,'story_direction':d,'narration_profile':narration.PROFILE,'visual_mode':'MULTI_IMAGE','voice_profile':'v','packaging_profile':'p','promoted':False}
        s['posts'][playback.key(p)]=p
    write(playback.path(root),s)
    def row(post='0',hours=168,count='0'):
        return {'episode_id':'EP00'+post,'platform':'douyin','account_key':'test','post_id':post,'published_at':base.isoformat(),'target_window':'D7','captured_at':(base+timedelta(hours=max(hours,181))).isoformat(),'metric_as_of_at':(base+timedelta(hours=hours)).isoformat(),'view_count':count,'view_metric_key':'douyin-views','view_label':'播放次数','view_count_raw':count,'source_kind':'manual_creator_dashboard','source_ref':str(proof),'unavailable_reason':'MISSING' if count=='' else ''}
    return row


@pytest.mark.parametrize('hours,valid',[(168,True),(180,True),(181,False)])
def test_d7_boundaries_and_replay(root,ops,hours,valid):
    r=ops(hours=hours);assert len(playback.import_rows(root,[r])['added'])==1
    assert playback.import_rows(root,[r])['added']==[]
    assert playback.load(root)['observations'][0]['window_valid']==valid


def test_playback_zero_missing_rounded_conflict(root,ops):
    playback.import_rows(root,[ops(count='0')]);assert playback.load(root)['observations'][0]['view_count']==0
    with pytest.raises(WorkflowError):playback.import_rows(root,[ops(count='1.2万')])
    with pytest.raises(WorkflowError,match='冲突'):playback.import_rows(root,[ops(count='1')])
    missing=ops(post='1',count='');missing['view_count_raw']='1.2万';missing['unavailable_reason']='ROUNDED_ONLY'
    playback.import_rows(root,[missing]);assert not playback.load(root)['observations'][-1]['window_valid']
    assert playback.report(root)['conclusion']=='现有样本不足以判断'


@pytest.mark.parametrize('delta,valid',[(4,True),(4.01,False)])
def test_pair_age_and_promotion(root,ops,delta,valid):
    playback.import_rows(root,[ops('0',168,'10'),ops('1',168+delta,'20')])
    r=playback.report(root);assert bool(r['cohorts'])==valid
    if valid:assert r['cohorts'][0]['conclusion']=='现有样本不足以判断'
    s=playback.load(root);next(iter(s['posts'].values()))['promoted']=True;write(playback.path(root),s)
    assert not playback.report(root)['cohorts']


def test_v8_vertical_lock_formal_package_then_human_wait(root,tmp_path):
    from history_workflow.core import ROLES
    from history_workflow.runner import run
    from test_workflow import review
    e=Episode(root,new_episode(root,'新版纵向合成',1800,2400)['episode'])
    e.content('source',{'id':'SRC001','title':'SYNTHETIC','genre':'TEST','locator':'P1','excerpt':'测试','access':'USER_PROVIDED','obtained_at':'2026-11-10'})
    e.content('claim',{'id':'C001','text':'合成','sources':['SRC001'],'reliability':'LIMITED','allowed_expression':'合成','reason':'test','paragraphs':['P001']})
    e.content('outline','仅合成测试提纲')
    narration.chapters(e,{'outline_hash':digest(e.s['outline']),'chapters':[{'id':'CH1','listener_knows':'合成背景','new_information':'合成信息','claims':['C001'],'transition':'合成承接','units':[6000,6200,6600]}]})
    for role in ('evidence','outline'):
        e.stage_review({'role':role,'input_hash':e.stage_signature(role),'reviewer':'synthetic-editor','evidence':'synthetic only','conclusion':'PASS','issues':[]})
    closing=e.s['writing_rules'].get('closing',{}).get('text','')
    text='合成主题。'+narration.PROFILE['greeting']+'字'*3500+'\n\n合成转折。'+'字'*3500+'\n\n合成结局。'
    if closing:text+='\n\n'+closing
    e.content('script',{'text':text,'author':'synthetic-writer'})
    narration.import_map(e,{'basis_hash':e.stage_signature('outline'),'script_hash':digest(text),'profile_hash':digest(e.s['narration_profile']),'paragraphs':[
        {'id':p['id'],'text_hash':digest(p['text']),'qualifications':['合成示例，仅验证软件'],
         **({'nature':'GREETING_CLOSING','claims':[],'sources':[]} if p['text']==closing else
            {'chapter':'CH1','nature':'FACT','claims':['C001'],'sources':['SRC001']})}
        for p in e.s['script']['paragraphs']]})
    settings=calibrated_state()['timing_calibration']['settings']
    data={'settings':settings,'settings_confirmed':True,'evidence':'SYNTHETIC','samples':[{'file':str(wav(tmp_path/f'sample{i}.wav',60)),'text':'字'*220,'review':{'reviewer':'synthetic','text_matches':True,'listened':True,'evidence':'not real listening'}} for i in range(2)]}
    timing.calibrate(e,data);timing.measure_estimate(e)
    for role in ROLES:
        if role in ('evidence','outline'):continue
        r=review(e,role)
        anchors = {'fact':['attribution'], 'oral':['listen'], 'clean':['edit'],
                   'coherence':['link'], 'narrative':['opening','turn','payoff']}[role]
        r.update(narration_profile_hash=digest(e.s['narration_profile']),narration_evidence={
            key:{'paragraph':p['id'],'quote':p['text'][:4],'reason':'SYNTHETIC ONLY '+key}
            for key,p in zip(anchors,e.s['script']['paragraphs'])})
        e.review(r)
    result=run(root,e.s['episode'])
    assert result['run_state']=='WAITING_USER',result
    assert any(c['action']=='lock' for c in result['completed'])
    live=Episode(root,e.s['episode']);assert live.s['formal_audio_task']['confirmed_settings']==settings
    assert not live.s['assets'] or all(a['kind']=='audio' for a in live.s['assets'].values())
    assert list((tmp_path/'desktop'/e.s['episode']/'01_故事文稿/MiniMax配音稿').glob('v*/MiniMax配音稿.txt'))


def test_sweep_preserves_cursor_and_does_not_upgrade_evidence(root):
    library.import_record(root,{'kind':'collection','id':'TEST','data':{'urls':['https://example.org/a','https://example.org/b']}})
    calls=[]
    def fetch(url):
        calls.append(url)
        if url.endswith('/b'):raise OSError('synthetic timeout')
        return 'Title: synthetic catalog\nnot a reviewed source'
    r=library.sweep_run(root,{'scope':'test','collection_id':'TEST','budget':3},fetch)
    assert r['cursor']==1 and r['requests_used']==2 and r['state']=='FAILED'
    assert library.query(root,'document')[0]['data']['access']=='CATALOG_ONLY'
    r=library.sweep_run(root,{'scope':'test','collection_id':'TEST'},lambda url:'Title: second')
    assert r['cursor']==2 and r['requests_used']==3 and r['state']=='DONE'


def test_same_case_selection_and_idempotency(root):
    bundle=Path(__file__).resolve().parents[1]/'incoming/handoff_v8_20261110';library.import_bundle(root,bundle)
    options=[]
    for i,cid in enumerate(('CASE-YANG-NAIWU','CASE-MA-XINYI','CASE-AYUN')):
        c=candidate(str(i));c['case_id']=cid;options.append(c)
    save_options(root,{'id':'cases','story_direction':'FOLK_CASE_STORY','options':options})
    a=select(root,'cases','0');b=select(root,'cases','0')
    assert a['episode']==b['episode'] and b['reused']
    e=Episode(root,a['episode']);assert e.s['story_direction']=='FOLK_CASE_STORY' and e.s['creative_brief']['selected']['case_snapshot']['revision']
    assert len(list(root.glob('EP[0-9][0-9][1-9]_*')))==1
    with pytest.raises(WorkflowError,match='容量'):select(root,'cases','1',minimum=2400,maximum=3000)


def test_projection_preserves_raw_content_reviews(root):
    e=Episode(root,new_episode(root,'策略测试')['episode'])
    e.s['assets']={'A001':{'kind':'audio','sha256':'synthetic','review':{'sha256':'synthetic'},'stale':False}}
    e.s['audio_acceptance']={'old':True};e.s['plan']={'old':True};before=copy.deepcopy(e.s['assets'])
    timing.set_policy(e,{'policy':{'playback_rate':1,'trim_seconds':0,'net_visual_seconds':0},'reason':'synthetic user choice'})
    assert e.s['assets']==before and e.s['audio_acceptance'] is None and e.s['plan'] is None


def test_timing_profile_tamper_requires_recalibration():
    s=calibrated_state();s['timing_calibration']['settings']['voice']='changed'
    with pytest.raises(WorkflowError,match='校准档案'):timing.estimate_state(s)


def test_six_pairs_and_account_isolation(root,ops):
    s=playback.load(root);original=list(s['posts'].values());rows=[]
    for i in range(6):
        for j,base in enumerate(original):
            post=str(2*i+j);p={**base,'post_id':post,'episode':'EP00'+post,'pair_id':str(i)}
            s['posts'][playback.key(p)]=p
            rows.append(ops(post=post,count='20' if j else '10'))
    write(playback.path(root),s);playback.import_rows(root,rows)
    r=playback.report(root);assert r['cohorts'][0]['valid_pairs']==6
    assert r['cohorts'][0]['conclusion']=='本轮方向2初步领先'
    s=playback.load(root);next(iter(s['posts'].values()))['account_key']='separate-account';write(playback.path(root),s)
    r=playback.report(root);assert r['cohorts'][0]['valid_pairs']==5
    assert r['cohorts'][0]['conclusion']=='现有样本不足以判断'


def test_runner_partial_delivery_and_replay(root,tmp_path,monkeypatch):
    from history_workflow import runner
    name=new_episode(root,'交付恢复测试')['episode']
    monkeypatch.setattr(runner,'action',lambda e:{'action_id':'test','action_type':'deliver','run_state':'RUNNABLE'})
    calls=[]
    def partial(e):calls.append(1);return {'pending':['stable_export']}
    monkeypatch.setattr(Episode,'deliver',partial)
    assert runner.run(root,name)['run_state']=='BLOCKED'
    target=tmp_path/'delivery';target.mkdir();(target/'file.txt').write_text('SYNTHETIC')
    write(target/'生产资料清单.json',{'files':{'file.txt':file_hash(target/'file.txt')}})
    def success(e):calls.append(1);return {'directory':str(target)}
    monkeypatch.setattr(Episode,'deliver',success)
    assert runner.run(root,name)['run_state']=='DONE'
    assert runner.run(root,name)['reused'] and len(calls)==2
    (target/'file.txt').write_text('changed')
    assert runner.run(root,name)['run_state']=='BLOCKED'
