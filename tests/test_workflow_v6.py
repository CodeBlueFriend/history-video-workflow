"""V6 contracts use synthetic fixtures, never production reviews or media."""
import copy
import json
from pathlib import Path
import pytest
from history_workflow.core import Episode, WorkflowError, initialize, new_episode, read, write, digest, file_hash
from history_workflow.coordinator import start, next_action, resolve_episode, sessions
from history_workflow.layout import DIRECTORIES, ensure_episode_layout
from history_workflow.workflow import derive, video_is_accepted, require_audio, covers_ready
from history_workflow.jobs import enqueue, register, visual_tasks
from history_workflow.intake import accept_audio, audio_arrived
from history_workflow.minimax import package
from history_workflow.quality import validate_record, validate_final, binding
from history_workflow.cli import main
from test_workflow import ep, lock, imported, wav, review, prepare_render


def test_formal_bounds_and_sample_history(tmp_path):
    initialize(tmp_path)
    for lo, hi in [(120,180), (899,900), (900,3601)]:
        with pytest.raises(WorkflowError): new_episode(tmp_path, '正式边界', lo, hi)
    assert Episode(tmp_path, new_episode(tmp_path, '正式合格', 900,3600)['episode']).s['production_kind']=='FORMAL'
    assert Episode(tmp_path, new_episode(tmp_path, '短样片',120,180,production_kind='SAMPLE')['episode']).s['production_kind']=='SAMPLE'


def test_start_never_resumes_or_budgets_and_next_requires_explicit_episode(tmp_path):
    root=tmp_path/'runtime';initialize(root,tmp_path/'desktop')
    with pytest.raises(WorkflowError,match='当前集未明确'): resolve_episode(root)
    a=start(root);b=start(root)
    assert a['session_id']!=b['session_id'] and a['budget'] is None
    assert next_action(root)['session_id']==b['session_id']
    assert not list(root.glob('EP001*'))
    name=new_episode(root,'在制集')['episode'];e=Episode(root,name)
    before=e.state_path.read_bytes(); c=start(root)
    assert e.state_path.read_bytes()==before and sessions(root)['active_episode_id']==name
    assert next_action(root)['session_id']==c['session_id']
    assert next_action(root,name)['episode_id']==name
    assert not list(root.glob('**/制作预算/*.json'))


def test_layout_complete_and_idempotent(ep,tmp_path):
    initialize(ep.root,tmp_path/'delivery')
    layout=ensure_episode_layout(ep);base=Path(layout['directory'])
    assert all((base/d).is_dir() for d in DIRECTORIES)
    marker=base/'02_音频素材/待导入/user.txt';marker.write_text('keep')
    assert ensure_episode_layout(ep)['created']==[] and marker.read_text()=='keep'
    assert not (base/'00_项目记录').exists()


def test_formal_writer_blocked_until_both_current_reviews(tmp_path):
    initialize(tmp_path);e=Episode(tmp_path,new_episode(tmp_path,'前置')['episode'])
    with pytest.raises(WorkflowError,match='evidence'):e.content('script',{'text':'测试','author':'test'})
    with pytest.raises(WorkflowError):enqueue(e,{'task_type':'writer','actor':'test','tool':'test'})
    assert e.s['script'] is None
    e.content('source',{'id':'SRC001','title':'合成','genre':'测试','locator':'段落','excerpt':'合成','access':'USER_PROVIDED','obtained_at':'2026-10-29'})
    e.content('claim',{'id':'C001','text':'测试','sources':['SRC001'],'reliability':'LIMITED','allowed_expression':'测试','reason':'测试','paragraphs':['P001']})
    e.content('outline','测试大纲')
    for role in ('evidence','outline'):
        e.stage_review({'role':role,'input_hash':e.stage_signature(role),'reviewer':'test reader','evidence':'合成，不是真实审核','conclusion':'PASS','issues':[]})
    e.content('script',{'text':'甲'*2700,'author':'test'})
    assert enqueue(e,{'task_type':'writer','actor':'test','tool':'test'})['state']=='PENDING'
    e.content('source',{'id':'SRC001','title':'修改','genre':'测试','locator':'段落','excerpt':'合成','access':'USER_PROVIDED','obtained_at':'2026-10-29'})
    with pytest.raises(WorkflowError):e.content('script',{'text':'新文稿','author':'test'})


def test_all_visual_queue_entries_block_before_audio(ep):
    lock(ep)
    for kind in ('audio-anchors','body-images','covers','timed-plan','external-edit'):
        with pytest.raises(WorkflowError):enqueue(ep,{'task_type':kind,'actor':'synthetic','tool':'test'})
    with pytest.raises(WorkflowError):ep.set_plan({'shots':[]})
    assert not ep.s.get('external_jobs')


def test_audio_file_change_stales_acceptance_and_jobs(ep,tmp_path):
    imported(ep,tmp_path)
    first=visual_tasks(ep);second=visual_tasks(ep)
    assert [j['job_id'] for j in first['jobs']]==[j['job_id'] for j in second['jobs']]
    assert accept_audio(ep)['reused']
    (ep.path/ep.s['assets']['A001']['path']).write_bytes(b'changed')
    with pytest.raises(WorkflowError):require_audio(ep)
    with pytest.raises(WorkflowError):visual_tasks(ep)
    assert derive(ep)['phase']=='AUDIO_IMPORT_REVIEW'


def test_draft_minimax_never_delivered_and_locked_retry_reuses(ep,tmp_path):
    initialize(ep.root,tmp_path/'desktop')
    a=package(ep)
    assert not (tmp_path/'desktop'/ep.s['episode']).exists()
    assert read(Path(a['folder'])/'配音映射.json')['source_stage']=='DRAFT_NOT_LOCKED'
    lock(ep)
    first=ep.s['minimax_package']['folder'];second=package(ep)
    assert second['reused'] and ep.s['minimax_package']['folder']==first
    base=tmp_path/'desktop'/ep.s['episode']
    assert (base/'02_音频素材/待导入').is_dir()
    assert list((base/'01_故事文稿/MiniMax配音稿').glob('v*/MiniMax配音稿.txt'))


def test_audio_intake_preserves_original_reuses_and_never_auto_accepts(ep,tmp_path):
    initialize(ep.root,tmp_path/'desktop');lock(ep)
    inbox=Path(ensure_episode_layout(ep)['inbox'])
    original=wav(inbox/'web.wav')
    result=audio_arrived(ep,stability_seconds=0)
    assert result['completed'][0]['decode_result']['result']=='PASS'
    assert original.exists() and ep.s['assets']['A001']['review'] is None
    assert not ep.s.get('audio_acceptance') and not result['visual_started']
    assert audio_arrived(ep,stability_seconds=0)['completed'][0]['reused']
    assert len(ep.s['audio_receipts'])==1


def test_multiple_misplaced_zero_and_bad_audio_are_not_guessed(ep,tmp_path):
    initialize(ep.root,tmp_path/'desktop');lock(ep)
    layout=ensure_episode_layout(ep);inbox=Path(layout['inbox'])
    (inbox/'zero.wav').touch();(inbox/'x.mp3.part').write_bytes(b'partial')
    with pytest.raises(WorkflowError,match='没有可接收'):audio_arrived(ep,stability_seconds=0)
    a=wav(inbox/'a.wav');b=wav(inbox/'b.wav')
    with pytest.raises(WorkflowError,match='多份'):audio_arrived(ep,stability_seconds=0)
    a.unlink();b.unlink();c=wav(Path(layout['directory'])/'wrong-place.wav')
    with pytest.raises(WorkflowError,match='兼容位置'):audio_arrived(ep,stability_seconds=0)
    result=audio_arrived(ep,{'task_id':ep.s['formal_audio_task']['task_id'],'confirmed_mapping':True,
                            'evidence':'synthetic user mapping','files':[{'id':'A001','file':str(c)}]},stability_seconds=0)
    assert result['completed'] and c.exists()


def test_partial_audio_tasks_do_not_accept(ep,tmp_path):
    lock(ep)
    ep.audio_package({'voice':'synthetic','settings':{'speed':1},'limit':3})
    ep.asset({'kind':'audio','id':'A001','file':str(wav(tmp_path/'a.wav')),'source':'test','rights':'test','confirmed_mapping':True})
    ep.verify_asset({'id':'A001','sha256':ep.s['assets']['A001']['sha256'],'reviewer':'test','evidence':'synthetic','checks':{k:True for k in ('no_omission','no_repeat','no_truncation','voice_preserved')}})
    with pytest.raises(WorkflowError):accept_audio(ep)
    assert not ep.s.get('audio_acceptance')


def test_formal_audio_machine_pass_does_not_replace_human(ep,tmp_path):
    lock(ep);ep.receive_audio({'file':str(wav(tmp_path/'a.wav')),'source':'test','rights':'test','confirmed_mapping':True})
    ep.s['production_kind']='FORMAL'  # Exercise the real formal gate with short synthetic media.
    data={'id':'A001','sha256':ep.s['assets']['A001']['sha256'],'reviewer':'test','evidence':'synthetic','checks':{k:True for k in ('no_omission','no_repeat','no_truncation','voice_preserved')}}
    with pytest.raises(WorkflowError,match='实际检查证据'):ep.verify_asset(data)
    assert ep.s['assets']['A001']['review'] is None


def test_external_partial_receipt_resume_and_stale_rejected(ep,tmp_path):
    imported(ep,tmp_path)
    j=enqueue(ep,{'task_type':'body-images','actor':'synthetic','tool':'test'})
    asset=ep.s['assets']['IMG001']
    data={'job_id':j['job_id'],'input_hashes':j['input_hashes'],'actor':'synthetic','tool':'test','state':'PARTIAL',
          'completed_steps':['execute'],'pending_steps':['register','review'],'outputs':[{'path':asset['path'],'sha256':asset['sha256']}],
          'evidence':['synthetic fixture'],'errors':[],'resume_action':'register then review'}
    register(ep,data)
    assert enqueue(ep,{'task_type':'body-images','actor':'synthetic','tool':'test'})['pending_steps']==['register','review']
    j2=enqueue(ep,{'task_type':'body-images','actor':'synthetic','tool':'test','regenerate':True})
    assert j2['operation_id']!=j['operation_id']
    ep.s['publication']={'title':'变更标题'}
    with pytest.raises(WorkflowError):register(ep,data)


def test_quality_full_playback_and_subtitle_scope(ep,tmp_path):
    proof=ep.path/'test-evidence.txt';proof.write_text('SYNTHETIC, NOT REAL PLAYBACK')
    evidence={'path':str(proof.relative_to(ep.path)),'sha256':file_hash(proof)}
    r={'check_type':'full_playback','method':'FRAME_SAMPLES','scope':'FULL','tool_or_person':'test','checked_at':'2026-10-29',
       'evidence_locator':evidence,'result':'PASS','input_hashes':{'test':'hash'},'limitations':[],'speed':1}
    with pytest.raises(WorkflowError,match='真人'):validate_record(ep,r,{'test':'hash'})
    r.update(method='HUMAN');validate_record(ep,r,{'test':'hash'})
    r.update(check_type='subtitles',method='MACHINE',scope='FULL',checks={'text':True})
    with pytest.raises(WorkflowError,match='逐卡'):validate_record(ep,r,{'test':'hash'})
    r.update(scope='ALL_CARDS',checks={'text':True,'segmentation':True,'timing':True})
    validate_record(ep,r,{'test':'hash'})
    proof.write_text('changed')
    with pytest.raises(WorkflowError):validate_record(ep,r,{'test':'hash'})


def test_false_final_status_never_unlocks_articles_or_delivery(ep):
    lock(ep);ep.s.update(status='FINAL_ACCEPTED',accepted={'evidence':'fake'})
    assert not video_is_accepted(ep)
    ep.timing({'rate':180})
    assert ep.s['status']!='FINAL_ACCEPTED' and ep.s['accepted'] is None
    from history_workflow.delivery import readiness
    assert not readiness(ep)['local_delivery_ready']


def test_cli_read_only_no_new_budget_or_state(ep,capsys):
    lock(ep)
    before={str(p):file_hash(p) for p in ep.path.rglob('*') if p.is_file()}
    for command in ('status','check','publication-check','next'):
        main(['--root',str(ep.root),command,ep.s['episode']])
    after={str(p):file_hash(p) for p in ep.path.rglob('*') if p.is_file()}
    assert before==after


def test_lock_partial_failure_recovers_without_relocking(ep,monkeypatch):
    import history_workflow.documents as docs
    original=docs.generate
    monkeypatch.setattr(docs,'generate',lambda *a,**k: (_ for _ in ()).throw(OSError('synthetic failure')))
    for role in ('evidence','outline','fact','narrative','oral','coherence','clean'):ep.review(review(ep,role))
    result=ep.lock();locked=copy.deepcopy(ep.s['lock'])
    assert result['completed']==['lock'] and result['pending'][0]=='document'
    monkeypatch.setattr(docs,'generate',original)
    result=ep.lock()
    assert not result['pending'] and ep.s['lock']==locked
    assert len(ep.s['documents'])==1


def test_reconcile_is_read_only(ep,tmp_path):
    from history_workflow.reconciliation import reconcile
    p=wav(tmp_path/'external.wav')
    ep.s['chatcut']={'file':str(p),'status':'FAKE_DONE'};ep.save('synthetic external claim')
    before=ep.state_path.read_bytes()
    result=reconcile(ep)
    assert result['mode']=='READ_ONLY_NOT_MIGRATED'
    assert any(r.get('measured_seconds')==2 for r in result['files'])
    assert ep.state_path.read_bytes()==before and not ep.s['accepted']


def test_five_formal_covers_check_title_dimensions_and_file_hash(ep,tmp_path):
    from PIL import Image
    from history_workflow.covers import DEFAULTS
    from history_workflow.publishing import video_title
    lock(ep)
    for i,(target,spec) in enumerate(DEFAULTS['targets'].items()):
        p=ep.path/f'test-cover-{i}.png';Image.new('RGB',(spec['width'],spec['height']),'gray').save(p)
        sha=file_hash(p)
        ep.s['assets'][f'COVER{i}']={'kind':'cover','path':p.name,'sha256':sha,'stale':False,'cover_target':target,
            'width':spec['width'],'height':spec['height'],'bytes':p.stat().st_size,'publication_title':video_title(ep.s),'review':{'sha256':sha}}
    ep.s['production_kind']='FORMAL'
    assert covers_ready(ep)['status']=='COMPLETE'
    ep.s['publication']={'title':'新标题'}
    assert covers_ready(ep)['ready_count']==0
    ep.s.pop('publication')
    p.write_bytes(b'changed')
    assert covers_ready(ep)['ready_count']==4
    ep.s['assets'].pop('COVER0')
    assert covers_ready(ep)['ready_count']==3


def test_formal_font_evidence_requires_actual_approved_font(ep,tmp_path):
    proof=ep.path/'font-log.txt';proof.write_text('synthetic rendered-font report')
    expected={'production':'fixture','video':'fixture'}
    r={'check_type':'font','method':'RENDER_LOG','scope':'FULL','tool_or_person':'synthetic','checked_at':'2026-10-30',
       'evidence_locator':{'path':proof.name,'sha256':file_hash(proof)},'input_hashes':expected,'result':'PASS',
       'limitations':[],'actual_font':'Unapproved fallback','matches_approved_font':True}
    ep.s['editing_defaults']['captions']={'font_family':'Lantinghei SC'}
    with pytest.raises(WorkflowError,match='实际字体'):validate_record(ep,r,expected)
    r['actual_font']='Lantinghei SC';validate_record(ep,r,expected)
    ep.s['editing_defaults']['episode_overrides']={ep.s['episode']:{'font_family':'Approved test override'}}
    with pytest.raises(WorkflowError):validate_record(ep,r,expected)
    r['actual_font']='Approved test override';validate_record(ep,r,expected)


def test_clock_past_present_future_and_expiration_are_independent(tmp_path):
    from datetime import timedelta
    from test_tags import CLOCK,snapshot,item
    from history_workflow.tags import import_snapshot,library,match,DEFAULTS
    for offset in (-10,0,10):
        current=CLOCK+timedelta(days=offset)
        data=snapshot();data['retrieved_at']=current.isoformat()
        import_snapshot(tmp_path,data,current)
        assert library(tmp_path,current)==data
        future=copy.deepcopy(data);future['retrieved_at']=(current+timedelta(seconds=1)).isoformat()
        with pytest.raises(WorkflowError,match='未来'):import_snapshot(tmp_path,future,current)
        missing=copy.deepcopy(data);missing['platforms'].pop('DOUYIN')
        with pytest.raises(WorkflowError,match='10个平台'):import_snapshot(tmp_path,missing,current)
    data=snapshot();data['platforms']['DOUYIN']['items']=[item()]
    result=match({'script':{'text':'张居正'}},DEFAULTS,data,['DOUYIN'],clock=CLOCK+timedelta(days=8))
    assert not result['platforms']['DOUYIN']['hot_matches']
    assert not result['platforms']['DOUYIN']['fresh']


def test_budget_same_inputs_reuse_and_price_change_not_retroactive(ep):
    from history_workflow.budget import save_preflight,start_run,finish_run,config
    first=save_preflight(ep);second=save_preflight(ep)
    assert first==second
    assert len(list((ep.path/'00_项目记录/制作预算').glob('启动预估_*.json')))==1
    cfg=config(ep.root);cfg['prices']['per_image_attempt']=2
    write(ep.root/'00_项目配置/制作预算配置.json',cfg)
    start_run(ep);cfg['prices']['per_image_attempt']=99
    write(ep.root/'00_项目配置/制作预算配置.json',cfg)
    result=finish_run(ep,{'usage':{'image_attempts':3},'evidence':'synthetic receipt'})
    assert result['cost_items']['image_attempts']==6 and result['actual_cost'] is None


def test_selection_retry_does_not_create_duplicate_or_destroy_inbox(tmp_path):
    from history_workflow.topics import save_options,select
    root=tmp_path/'runtime';initialize(root,tmp_path/'desktop');start(root)
    data={'id':'synthetic','options':[{'id':str(i),'title':f'合成{i}','summary':'测试','angle':'测试','celebrity_relation':'合成人物',
      'suspense':'测试','sources_boundary':'不是真实史料','fiction_boundary':'仅单元测试','duration_seconds':[900,1800],
      'story':{'storyline_id':f'test-{i}','characters':['合成人物'],'core_event':f'独立事件{i}','conflict':f'冲突{i}',
               'turning_points':[f'转折{i}'],'outcome':f'结果{i}','distinctness_note':'仅合成测试'}} for i in range(3)]}
    save_options(root,data)
    first=select(root,'synthetic','0');second=select(root,'synthetic','0')
    assert first['episode']==second['episode'] and second['reused']
    assert len(list(root.glob('EP001*')))==1 and next_action(root)['episode_id']==first['episode']
    for options in [data['options'][:2], [{k:v for k,v in o.items() if k!='suspense'} for o in data['options']]]:
        with pytest.raises(WorkflowError):save_options(root,{'id':'bad','options':options})


def test_full_formal_audio_acceptance_requires_real_files_all_evidence(tmp_path):
    from history_workflow.quality import validate_audio
    root=tmp_path/'runtime';initialize(root)
    e=Episode(root,new_episode(root,'正式音频门',900,1800)['episode'])
    e.content('source',{'id':'SRC001','title':'合成','genre':'测试','locator':'段落','excerpt':'合成','access':'USER_PROVIDED','obtained_at':'2026-10-30'})
    e.content('claim',{'id':'C001','text':'测试','sources':['SRC001'],'reliability':'LIMITED','allowed_expression':'测试','reason':'测试','paragraphs':['P001']})
    e.content('outline','合成提纲')
    for role in ('evidence','outline'):
        e.stage_review({'role':role,'input_hash':e.stage_signature(role),'reviewer':'reader','evidence':'SYNTHETIC','conclusion':'PASS','issues':[]})
    e.content('script',{'text':'甲'*2700,'author':'writer'})
    e.timing({'rate':180})
    lock(e)
    e.receive_audio({'file':str(wav(tmp_path/'formal.wav',900)),'confirmed_mapping':True,'source':'synthetic','rights':'test only'})
    a=e.s['assets']['A001'];proof=e.path/'audio-test-evidence.txt';proof.write_text('SYNTHETIC TEST RECORD; NO HUMAN LISTENING WAS PERFORMED')
    checks={k:True for k in ('no_omission','no_repeat','no_truncation','voice_preserved')}
    records=[]
    for kind in ('audio_decode','audio_alignment','human_listening'):
        records.append({'check_type':kind,'method':'HUMAN' if kind=='human_listening' else 'TEST','scope':'FULL','speed':1,
          'tool_or_person':'SYNTHETIC TEST ACTOR','checked_at':'2026-10-30','evidence_locator':{'path':proof.name,'sha256':file_hash(proof)},
          'result':'PASS','input_hashes':{'audio':a['sha256'],'narration':digest(e.s['script']['text'])},'limitations':['Synthetic schema test only']})
    data={'id':'A001','sha256':a['sha256'],'reviewer':'synthetic','evidence':'test only','checks':checks,'quality_evidence':records[:2]}
    with pytest.raises(WorkflowError,match='human_listening'):e.verify_asset(data)
    data['quality_evidence']=records;e.verify_asset(data)
    result=accept_audio(e)
    assert result['acceptance']['seconds']==900 and len(result['next']['jobs'])==3
    proof.write_text('changed evidence')
    with pytest.raises(WorkflowError):require_audio(e)


def test_explicit_activate_overrides_pending_topic_session(ep):
    from history_workflow.coordinator import activate
    start(ep.root)
    assert next_action(ep.root)['phase']=='TOPIC_DISCOVERY'
    activate(ep.root,ep.s['episode'])
    assert next_action(ep.root)['episode_id']==ep.s['episode']


def test_job_start_enforces_serial_order_and_input_change(ep,tmp_path):
    from history_workflow.jobs import start_job
    imported(ep,tmp_path)
    body=enqueue(ep,{'task_type':'body-images','actor':'test','tool':'test'})
    with pytest.raises(WorkflowError,match='audio-anchors'):start_job(ep,{'job_id':body['job_id']})
    anchor=enqueue(ep,{'task_type':'audio-anchors','actor':'test','tool':'test'})
    start_job(ep,{'job_id':anchor['job_id']})
    p=ep.path/'synthetic-anchors.json';write(p,{'note':'Synthetic anchor fixture, not production alignment'})
    register(ep,{'job_id':anchor['job_id'],'actor':'test','tool':'test','state':'SUCCEEDED','input_hashes':anchor['input_hashes'],
                 'completed_steps':['execute','register','review'],'pending_steps':[],'outputs':[{'path':p.name,'sha256':file_hash(p)}],
                 'evidence':['test only'],'errors':[],'resume_action':'body-images'})
    assert start_job(ep,{'job_id':body['job_id']})['state']=='RUNNING'
    with pytest.raises(WorkflowError,match='已在运行'):
        start_job(ep,{'job_id':body['job_id']})
    ep.s['publication']={'title':'new title'}
    with pytest.raises(WorkflowError):start_job(ep,{'job_id':body['job_id']})


def test_handoff_and_document_retries_reuse_verified_outputs(ep,tmp_path):
    from history_workflow.core import CAPS
    imported(ep,tmp_path)
    write(ep.root/'00_项目配置/已核验工具.json',{'name':'TEST','version':'test','tester':'synthetic','checks':{k:{'passed':True,'evidence':'test only'} for k in CAPS}})
    first=ep.handoff();revision=ep.s['revision'];second=ep.handoff()
    assert first['archive']==second['archive'] and second['reused'] and ep.s['revision']==revision
    document=ep.document('TIMED');again=ep.document('TIMED')
    assert document['version']==again['version'] and again['reused']


def test_legacy_adoption_requires_report_version_and_regular_gates(ep,tmp_path):
    from history_workflow.reconciliation import reconcile,adopt
    from PIL import Image
    lock(ep)
    p=ep.path/'legacy.png';Image.new('RGB',(100,100),'gray').save(p)
    report=tmp_path/'reconciliation.json';write(report,reconcile(ep))
    data={'reconciliation_file':str(report),'reconciliation_sha256':file_hash(report),'input_hash':ep.signature(),
          'mapping_evidence':'Synthetic verified mapping','assets':[{'kind':'image','id':'IMG001','file':str(p),
          'source':'test','rights':'test','confirmed_mapping':True,'scene':'test','paragraphs':['P001']}]}
    result=adopt(ep,data)
    assert result['failed'] and result['pending']==['IMG001'] and not ep.s['assets']
    assert p.exists() and result['completed']==[]


def test_article_before_video_only_for_explicit_existing_exception(ep):
    from history_workflow.articles import ensure_task
    lock(ep);ep.s['production_kind']='FORMAL'
    with pytest.raises(WorkflowError,match='视频有效验收'):ensure_task(ep)


def test_legacy_boolean_cover_review_is_pending_not_a_crash(ep,tmp_path):
    from PIL import Image
    from history_workflow.publishing import video_title
    p=ep.path/'legacy-cover.png';Image.new('RGB',(1920,1080),'gray').save(p)
    ep.s['assets']['legacy']={'kind':'cover','cover_target':'LANDSCAPE_16_9','width':1920,'height':1080,
       'path':p.name,'sha256':file_hash(p),'review':True,'publication_title':video_title(ep.s)}
    assert covers_ready(ep)['ready_count']==0


def test_cli_list_reports_derived_phase_without_writing(ep,capsys):
    before=ep.state_path.read_bytes()
    assert main(['--root',str(ep.root),'list'])==0
    rows=json.loads(capsys.readouterr().out)
    assert rows[0]['next_action']['phase']=='SCRIPT_REVIEW'
    assert ep.state_path.read_bytes()==before


def test_delivery_preserves_independent_srt_and_bound_evidence(ep,tmp_path,monkeypatch):
    from history_workflow.core import CAPS
    from history_workflow.quality import register as quality_register
    from history_workflow.publishing import save_package
    imported(ep,tmp_path);initialize(ep.root,tmp_path/'desktop')
    write(ep.root/'00_项目配置/已核验工具.json',{'name':'TEST','version':'test','tester':'synthetic','checks':{k:{'passed':True,'evidence':'test only'} for k in CAPS}})
    ep.handoff()
    video=tmp_path/'test.mp4';video.write_bytes(b'synthetic mocked media')
    settings,attempt=prepare_render(ep,tmp_path,monkeypatch)
    ep.register_export({'file':str(video),'project_url':'https://example.invalid/test','settings':settings,'executed_by':'synthetic','render_attempt_id':attempt['render_attempt_id']})
    srt=ep.path/'05_AI剪辑交接包/字幕/test.srt';srt.parent.mkdir(exist_ok=True,parents=True);srt.write_text('1\n00:00:00,000 --> 00:00:02,000\n合成字幕\n')
    proof=ep.path/'synthetic-subtitle-report.json';write(proof,{'note':'synthetic test only'})
    quality_register(ep,{'check_type':'subtitles','method':'SYNTHETIC','scope':'ALL_CARDS','tool_or_person':'synthetic','checked_at':'2026-10-30',
      'evidence_locator':{'path':proof.name,'sha256':file_hash(proof)},'input_hashes':binding(ep),'result':'PASS','limitations':['synthetic fixture'],
      'checks':{'text':True,'segmentation':True,'timing':True},'artifacts':{'srt':{'path':str(srt.relative_to(ep.path)),'sha256':file_hash(srt)}}})
    save_package(ep)
    result=ep.deliver()
    assert (Path(result['directory'])/srt.relative_to(ep.path)).read_text()==srt.read_text()
    assert list((tmp_path/'desktop'/ep.s['episode']/'05_剪辑资料/字幕').glob('*.srt'))
    srt.write_text('changed')
    with pytest.raises(WorkflowError):ep.deliver()
