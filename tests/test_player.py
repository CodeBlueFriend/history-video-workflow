import copy
import pytest
from history_workflow.core import WorkflowError
from history_workflow.player import MODE, DEFAULTS, select, order, package
from history_workflow.jobs import enqueue, start_job, inputs
from test_workflow import ep, lock, imported


def test_player_budget_uses_cover_but_keeps_script_duration(ep):
    from history_workflow.budget import preflight, DEFAULTS as BUDGET
    lock(ep)
    original = preflight(ep.s, BUDGET)
    select(ep, '用户选择播放器版本')
    player = preflight(ep.s, BUDGET)
    assert player['workload']['body_images'] == 0
    assert player['additional_body_images_needed'] == 0
    assert player['workload']['covers'] == original['workload']['covers']
    assert player['estimated_video_seconds'] == original['estimated_video_seconds']
    assert original['workload']['body_images'] > 0


def test_profile_does_not_rewrite_script_or_original_policy(ep):
    lock(ep)
    before=copy.deepcopy(ep.s)
    result=select(ep,'用户明确要求新增单场景播放器版本')
    assert ep.s['script']==before['script'] and ep.s['lock']==before['lock']
    assert ep.s.get('visual_policy')==before.get('visual_policy')
    assert result['profile']['body_images']==0
    assert order(ep.s)==('audio-anchors','covers','player-assets','external-edit')
    assert order({})==('audio-anchors','body-images','covers','timed-plan','external-edit')
    assert select(ep,'用户明确要求新增单场景播放器版本')['reused']


def test_profile_never_bypasses_audio(ep,tmp_path):
    lock(ep);select(ep,'测试授权')
    for kind in ('covers','player-assets'):
        with pytest.raises(WorkflowError):enqueue(ep,{'task_type':kind,'actor':'test','tool':'test'})
    with pytest.raises(WorkflowError):package(ep,tmp_path/'font.ttf')


def test_player_order_still_requires_actual_anchor_receipt(ep,tmp_path):
    imported(ep,tmp_path);select(ep,'测试授权')
    job=enqueue(ep,{'task_type':'covers','actor':'test','tool':'test'})
    with pytest.raises(WorkflowError,match='audio-anchors'):start_job(ep,{'job_id':job['job_id']})
    unsupported=enqueue(ep,{'task_type':'body-images','actor':'test','tool':'test'})
    with pytest.raises(WorkflowError,match='不使用'):start_job(ep,{'job_id':unsupported['job_id']})
    old=inputs(ep,'covers');ep.s['player_variant']['profile']['account_name']='另一个账号'
    assert inputs(ep,'covers')!=old


def test_silence_envelope_is_zero_and_bound_to_file(tmp_path):
    from test_workflow import wav
    from history_workflow.player import audio_envelope
    from history_workflow.core import file_hash
    import wave
    p=tmp_path/'silence.wav'
    with wave.open(str(p), 'wb') as stream:
        stream.setnchannels(1); stream.setsampwidth(2); stream.setframerate(8000)
        stream.writeframes(b'\x00\x00'*8000)
    x=audio_envelope(p)
    assert x['source_sha256']==file_hash(p)
    assert x['samples_per_second']==20 and len(x['values'])==20
    assert x['silent_audio'] and set(x['values'])=={0}
