import copy
import pytest
from test_workflow import ep
from history_workflow.core import digest, read, WorkflowError
from history_workflow.minimax import package, check, DEFAULT


def test_preserve_and_version(ep):
    ep.s['minimax_config_snapshot'] = {**DEFAULT, 'pacing_version': 1}
    original = copy.deepcopy(ep.s['script'])
    plan = {'script_hash': digest(original['text']), 'paragraphs': {'P001': {'insertions': [{'offset': 2, 'tag': '<#0.5#>'}, {'offset': 4, 'tag': '(breath)'}]}}}
    first = package(ep, plan)
    data = read(ep.path / ep.s['minimax_package']['folder'] / '配音映射.json')
    assert data['paragraphs'][0]['spoken'] == '甲乙<#0.5#>丙丁(breath)戊己。'
    assert ep.s['script'] == original
    assert ep.s['audio_tasks'] == []
    assert data['web_support'] == 'NOT_VERIFIED'
    assert check(ep)['status'] == 'CURRENT'
    second = package(ep)
    assert second['version'] == first['version'] + 1
    from pathlib import Path
    assert Path(first['folder']).exists()
    ep.s['script']['text'] += '变化'
    assert check(ep)['status'] == 'STALE'


@pytest.mark.parametrize('tag,model', [('(sad)', 'speech-2.8-hd'), ('(breath)', 'speech-2.6-hd'), ('<#0#>', 'speech-2.8-hd'), ('<#0.333#>', 'speech-2.8-hd')])
def test_reject_bad_controls(ep, tag, model):
    with pytest.raises(WorkflowError):
        package(ep, {'script_hash': digest(ep.s['script']['text']), 'model': model, 'paragraphs': {'P001': {'insertions': [{'offset': 2, 'tag': tag}]}}})
    assert 'minimax_package' not in ep.s


def test_reject_stale_plan_and_unsupported_emotion(ep):
    with pytest.raises(WorkflowError):
        package(ep, {'script_hash': 'old'})
    with pytest.raises(WorkflowError):
        package(ep, {'script_hash': digest(ep.s['script']['text']), 'paragraphs': {'P001': {'emotion': 'whisper'}}})
