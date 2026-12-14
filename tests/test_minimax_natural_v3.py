import pytest
from test_workflow import ep
from history_workflow.core import WorkflowError,digest
from history_workflow.minimax import DEFAULT,transform,spoken_text,pause_seconds,package,check

def script():
 return {'text':'雍正年间。曾静投书。\n\n案件有了变化。','paragraphs':[{'id':'P001','text':'雍正年间。曾静投书。'},{'id':'P002','text':'案件有了变化。'}]}
def support():return {'model':'speech-2.8-hd','model_verified':True,'web_verified':True,'evidence':'模型文档及网页测试记录'}
def item(offset,tag):return {'offset':offset,'tag':tag,'purpose':'语意转折','reason':'句末停顿有助理解','listening_evidence':'对照试听编号001','context':'normal'}
def test_zero_tags_and_legacy():
 long='甲'*85+'。'+'乙'*30+'。'
 rows=transform({'paragraphs':[{'id':'P001','text':long},{'id':'P002','text':'完。'}]},DEFAULT,{})
 assert spoken_text(rows)==long+'\n\n完。' and pause_seconds(rows)==0
 old=transform({'paragraphs':[{'id':'P001','text':long}]},{**DEFAULT,'pacing_version':1},{})
 assert '<#0.35#>' in old[0]['spoken']
def test_valid_confirmed_pause():
 rows=transform(script(),DEFAULT,{'support':support(),'paragraphs':{'P001':{'insertions':[item(5,'<#0.6#>')]}}})
 assert rows[0]['spoken']=='雍正年间。<#0.6#>曾静投书。'
 assert pause_seconds(rows)==.6
@pytest.mark.parametrize('plan',[
 {'support':support(),'paragraphs':{'P001':{'insertions':[item(2,'<#0.5#>')]}}},
 {'support':support(),'paragraphs':{'P001':{'insertions':[item(5,'(sad)')]}}},
 {'support':support(),'paragraphs':{'P001':{'insertions':[{'offset':5,'tag':'<#0.5#>'}]}}},
 {'paragraphs':{'P001':{'insertions':[item(5,'<#0.5#>')]}}},
 {'support':{**support(),'model':'speech-2.6-hd'},'paragraphs':{'P001':{'insertions':[item(5,'(chuckle)')]}}},
 {'support':support(),'paragraphs':{'P001':{'insertions':[item(5,'<#0.5#>'),item(5,'(emm)')]}}},
])
def test_reject_unsafe(plan):
 with pytest.raises(WorkflowError):transform(script(),DEFAULT,plan)
def test_plan_stale_and_end_to_end(ep):
 ep.s['minimax_config_snapshot']={**DEFAULT}
 first=package(ep)
 from pathlib import Path
 path=Path(first['folder'])
 assert (path/'MiniMax配音稿.txt').read_text()==ep.s['script']['text']
 assert check(ep)['status']=='CURRENT'
 with pytest.raises(WorkflowError):package(ep,{'script_hash':'old','paragraphs':{}})

def test_suffering_laughter_rejected():
 plan={'support':support(),'paragraphs':{'P001':{'insertions':[{**item(5,'(chuckle)'),'context':'suffering'}]}}}
 with pytest.raises(WorkflowError,match='不使用轻笑'):transform(script(),DEFAULT,plan)

def test_plan_invalidation_and_fingerprint(ep):
 from history_workflow.minimax import set_plan
 ep.s['minimax_config_snapshot']={**DEFAULT}
 ep.s['assets']={'A001':{'kind':'audio','stale':False}}
 ep.s['audio_acceptance']={'accepted':True};ep.s['user_audio_acceptance']={'accepted':True};ep.s['estimate']={'in_range':True};ep.s['timing_calibration']={'old':True};ep.s['formal_audio_task']={'task_id':'old'}
 plan={'script_hash':digest(ep.s['script']['text']),'model':'speech-2.8-hd','support':support(),'paragraphs':{'P001':{'insertions':[item(3,'<#0.5#>')]}}}
 # fixture has no punctuation boundary at offset 3; rejected without mutating state.
 with pytest.raises(WorkflowError):set_plan(ep,plan)
 assert ep.s['assets']['A001']['stale'] is False
 zero={'script_hash':digest(ep.s['script']['text']),'paragraphs':{}}
 assert set_plan(ep,zero)['status']=='UPDATED'
 assert ep.s['assets']['A001']['stale'] is True and ep.s['audio_acceptance'] is None
 assert ep.s['user_audio_acceptance'] is None
 assert ep.s['timing_calibration'] is None and ep.s['estimate'] is None
 assert set_plan(ep,zero)['status']=='UNCHANGED'

def test_pronunciation_and_pause_accounting():
 cfg={**DEFAULT,'readings':{'曾静':'曾敬'}}
 rows=transform(script(),cfg,{'support':support(),'paragraphs':{'P001':{'insertions':[item(5,'<#0.6#>')]}}})
 assert rows[0]['original']=='雍正年间。曾静投书。'
 assert rows[0]['reading_text']=='雍正年间。曾敬投书。'
 assert rows[0]['spoken'].replace('<#0.6#>','')==rows[0]['reading_text']
 assert pause_seconds(rows)==.6

def test_measured_full_audio_is_duration_only_and_hash_bound(tmp_path, monkeypatch):
 from history_workflow import timing
 audio=tmp_path/'full.wav';audio.write_bytes(b'synthetic audio bytes')
 monkeypatch.setattr(timing,'duration',lambda path:1600.0)
 source=script(); h=digest(source['text'])
 state={'episode':'EP_TEST','script':source,'range':[1500,2100],
        'minimax_config_snapshot':{**DEFAULT},'minimax_package':{'package_hash':'package-1'},
        'direct_audio_policy':{'status':'USER_AUTHORIZED_DIRECT_FULL_AUDIO','episode':'EP_TEST',
                               'script_hash':h,'authorization_text':'synthetic authorization',
                               'rate_range':[160,220]},
        'direct_full_audio_measurement':{'status':'DECODED_DURATION_ONLY','path':str(audio),
                                         'audio_sha256':timing.file_hash(audio),'duration_seconds':1600.0,
                                         'script_hash':h,'minimax_package_hash':'package-1'}}
 result=timing.estimate_state(state)
 assert result['basis']=='MEASURED_FULL_AUDIO_PENDING_CONTENT_REVIEW'
 assert result['prediction_interval']==[1600.0,1600.0] and result['in_range']
 state['direct_full_audio_measurement']['minimax_package_hash']='old'
 with pytest.raises(WorkflowError):timing.estimate_state(state)
