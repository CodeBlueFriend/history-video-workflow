import pytest
from history_workflow.core import WorkflowError
from history_workflow.rendering import abort, complete, set_profile, start, validate_export
from test_workflow import ep as ep_fixture, imported, prepare_render


def make_episode(tmp_path):
    return ep_fixture.__wrapped__(tmp_path)


def test_render_profile_is_idempotent_and_binds_a_short_sample(tmp_path,monkeypatch):
    ep=make_episode(tmp_path)
    imported(ep,tmp_path)
    settings,attempt=prepare_render(ep,tmp_path,monkeypatch)
    assert ep.s['render_profile']['settings']==settings
    assert ep.s['render_profile']['sample_seconds']==10
    assert len(ep.s['render_attempts'])==1
    with pytest.raises(WorkflowError,match='已有全片渲染运行中'):
        start(ep,{'reason':'INITIAL','notes':'duplicate claim'})


def test_failed_render_requires_receipt_before_retry(tmp_path,monkeypatch):
    ep=make_episode(tmp_path)
    imported(ep,tmp_path)
    _,attempt=prepare_render(ep,tmp_path,monkeypatch)
    failed=abort(ep,{'render_attempt_id':attempt['render_attempt_id'],'reason':'synthetic renderer failure','evidence':'synthetic test receipt'})
    assert failed['state']=='FAILED'
    retry=start(ep,{'reason':'FAILED_RENDER','notes':'retry after recorded synthetic failure','evidence':'synthetic retry receipt'})
    assert retry['state']=='RUNNING'


def test_export_must_match_frozen_settings_and_success_is_not_repeated(tmp_path,monkeypatch):
    ep=make_episode(tmp_path)
    imported(ep,tmp_path)
    settings,attempt=prepare_render(ep,tmp_path,monkeypatch)
    bad={'settings':{**settings,'resolution':'1920x1080'},'render_attempt_id':attempt['render_attempt_id']}
    with pytest.raises(WorkflowError,match='与冻结规格不符'):
        validate_export(ep,bad)
    complete(ep,{'settings':settings,'render_attempt_id':attempt['render_attempt_id']},{'sha256':'synthetic-video-hash'})
    with pytest.raises(WorkflowError,match='禁止重复渲染'):
        start(ep,{'reason':'INITIAL','notes':'duplicate full export'})


def test_failed_short_sample_check_does_not_freeze_profile(tmp_path):
    ep=make_episode(tmp_path)
    imported(ep,tmp_path)
    sample=tmp_path/'sample.mp4';sample.write_bytes(b'synthetic')
    with pytest.raises(WorkflowError,match='短样片必须逐项通过'):
        set_profile(ep,{'settings':{'resolution':'1280x720','frame_rate':30,'video_codec':'h264','quality':'CRF23','audio_policy':'copy'},
          'sample_file':str(sample),'checks':{'picture':False},'reviewer':'test','notes':'expected rejection'})
    assert 'render_profile' not in ep.s


def test_quality_revision_keeps_quality_failure_reason(tmp_path, monkeypatch):
    ep=make_episode(tmp_path)
    imported(ep,tmp_path)
    settings,attempt=prepare_render(ep,tmp_path,monkeypatch)
    complete(ep,{'settings':settings,'render_attempt_id':attempt['render_attempt_id']},
             {'sha256':'synthetic-first-video'})
    ep.s['plan']['shots'][0]['purpose']='synthetic local motion repair'
    set_profile(ep,{'settings':settings,'sample_file':str(tmp_path/'sample.mp4'),
      'checks':dict.fromkeys(('picture','captions','motion','audio','compatibility','size_estimate'),True),
      'reviewer':'synthetic test','notes':'new sample after local quality repair',
      'change_reason':'QUALITY_FAILURE','change_notes':'synthetic motion failure'})
    with pytest.raises(WorkflowError):
        start(ep,{'reason':'USER_CHANGED_SPECS','notes':'wrong attribution','evidence':'test'})
    retry=start(ep,{'reason':'QUALITY_FAILURE','notes':'local repair','evidence':'synthetic report'})
    assert retry['reason']=='QUALITY_FAILURE'
