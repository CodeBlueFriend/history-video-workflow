import copy
import pytest
from test_workflow import ep
from history_workflow.core import WorkflowError, read, digest
from history_workflow.minimax import DEFAULT, transform, spoken_text, pause_seconds, package, check
from history_workflow.narration import validate_orientation


def test_boundaries_and_subset_preserve_spoken_text():
    script={'paragraphs':[{'id':f'P{i:03d}','text':t} for i,t in enumerate(['清朝同治年间。','杨乃武有举人功名。','案件转到北京。'],1)],'section_start_paragraphs':['P003']}
    cfg={**DEFAULT,'pacing_version':2,'paragraph_pause_seconds':.6,'section_pause_seconds':1.0}
    rows=transform(script,cfg,{})
    assert spoken_text(rows)=='清朝同治年间。\n\n<#0.6#>杨乃武有举人功名。\n\n<#1#>案件转到北京。'
    assert pause_seconds(rows)==1.6
    assert pause_seconds(rows[1:])==1.0
    assert not spoken_text(rows[1:]).startswith('<#')
    assert all('<#' not in r['spoken'] for r in rows)
    legacy=transform(script,DEFAULT,{})
    assert spoken_text(legacy)=='\n\n'.join(p['text'] for p in script['paragraphs'])


@pytest.mark.parametrize('bad',[True,0,-1,float('nan'),float('inf'),.333,100])
def test_invalid_boundary_duration(bad):
    with pytest.raises(WorkflowError):
        transform({'paragraphs':[{'id':'P001','text':'正文。'}]}, {**DEFAULT,'pacing_version':2,'paragraph_pause_seconds':bad,'section_pause_seconds':1}, {})


def test_package_pacing_change_invalidates_without_changing_words(ep):
    ep.s['minimax_config_snapshot']={**DEFAULT,'pacing_version':2,'paragraph_pause_seconds':.6,'section_pause_seconds':1}
    package(ep)
    assert check(ep)['status']=='CURRENT'
    original=ep.s['script']['text']
    ep.s['script']['section_start_paragraphs']=['P001']
    assert ep.s['script']['text']==original
    assert check(ep)['status']=='STALE'


def test_case_background_gate_and_legacy():
    state={'story_subtype':'CASE','narration_profile':{'case_orientation_required':True},'sources':{'SRC001':{}},'script':{'paragraphs':[{'id':'P001','text':'清朝同治年间，浙江余杭。杨乃武有举人功名。'}]}}
    evidence={'paragraph':'P001','quote':'清朝同治年间','sources':['SRC001']}
    mapping={'case_orientation':{'era':evidence,'place':{**evidence,'quote':'浙江余杭'},'people':[{**evidence,'name':'杨乃武','identity':'有功名读书人','relation':'葛家原房东','situation':'被卷入案件'}]}}
    validate_orientation(state,mapping)
    for field in ('era','place','people'):
        bad=copy.deepcopy(mapping);del bad['case_orientation'][field]
        with pytest.raises(WorkflowError):validate_orientation(state,bad)
    bad=copy.deepcopy(mapping);bad['case_orientation']['era']['quote']='唐朝'
    with pytest.raises(WorkflowError):validate_orientation(state,bad)
    state['narration_profile']={'version':1}
    validate_orientation(state,{})


def test_pause_config_change_cannot_reuse_calibration():
    from history_workflow.timing import estimate_state
    cfg={**DEFAULT,'pacing_version':2,'paragraph_pause_seconds':.6,'section_pause_seconds':1}
    calibration={'minimax_config':{**cfg,'readings':{}},'readings':{}}
    calibration['hash']=digest(calibration)
    state={'script':{'text':'案件正文'},'minimax_config_snapshot':{**cfg,'paragraph_pause_seconds':.8},'timing_calibration':calibration}
    with pytest.raises(WorkflowError,match='重新校准'):
        estimate_state(state)
