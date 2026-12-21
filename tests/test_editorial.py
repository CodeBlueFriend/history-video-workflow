"""Isolated V8 synthetic episodes. No production state or real approval."""
import copy
import json
import pytest
from history_workflow import cli, narration, runner
from history_workflow.core import Episode, WorkflowError, digest, initialize, new_episode, read, write
from history_workflow.migration import upgrade
from test_workflow import review


@pytest.fixture
def draft(tmp_path):
    root = tmp_path / 'runtime'
    initialize(root, tmp_path / 'output')
    upgrade(root)
    e = Episode(root, new_episode(root, '合成校验稿')['episode'])
    for n in ('1', '2'):
        e.content('source', dict(id='SRC'+n, title='测试', genre='合成', locator=n, excerpt='甲送信',
                                 access='USER_PROVIDED', obtained_at='2026-12-21'))
    e.content('claim', dict(id='C1', text='甲送信', sources=['SRC1'], reliability='SUPPORTED',
                            allowed_expression='合成', reason='测试'))
    e.content('timeline', ['先送后退'])
    e.content('outline','送信却被退回')
    narration.chapters(e, {'outline_hash': digest(e.s['outline']), 'chapters':[
        dict(id='CH1', listener_knows='甲替人送信', new_information='送信人没有地址', transition='门房退回信件', claims=['C1'], units=[1,2,3]),
        dict(id='CH2', listener_knows='信被退回', new_information='收信人搬家', transition='甲只得折返', claims=['C1'], units=[1,2,3])]})
    for role in ('evidence','outline'):
        e.stage_review(dict(role=role, input_hash=e.stage_signature(role), reviewer='检查员',
                            evidence='合成测试用', conclusion='PASS', issues=[]))
    return e


def script(e):
    return dict(author='Alice', text='\n\n'.join(['信为什么被退回？', e.s['narration_profile']['greeting'],
             '门房说，收信的人搬走了。', '甲只好带着信回家。', e.s['writing_rules']['closing']['text']]))


def mapping(e):
    data = read(runner.run(e.root, e.s['episode'])['next']['task_packet']['template'])
    for i, row in enumerate(data['paragraphs']):
        if not row['nature']:
            row.update(nature='FACT', chapter='CH1' if i < 2 else 'CH2', claims=['C1'], sources=['SRC1'])
    return data


def receipt(e, role):
    data = review(e, role)
    notes = {'narrative': [('opening',0),('turn',2),('payoff',3)],
             'oral':[('listen',2)], 'coherence':[('link',2)]}
    data.update(narration_profile_hash=digest(e.s['narration_profile']), narration_evidence={
        name:dict(paragraph=p['id'], quote=p['text'], reason='测试'+name)
        for name, index in notes[role] for p in [e.s['script']['paragraphs'][index]]})
    return data


def test_actual_cli_flow_before_audio(draft, tmp_path, capsys):
    e = draft
    def cmd(name,*args):
        assert cli.main(['--root', str(e.root), name, e.s['episode'], *args]) == 0
        return json.loads(capsys.readouterr().out)
    task = read(cmd('writer-task')['packet'])
    assert task['timeline'] == ['先送后退'] and task['assignment']['chapters'][1]['change'] == '收信人搬家'
    path = tmp_path/'script.json'
    write(path,script(e))
    result = cmd('content','script',str(path))
    assert 'editor_hints' in result
    assert cmd('next')['action_type']=='paragraph-evidence'
    e = Episode(e.root,e.s['episode'])
    write(path, mapping(e))
    cmd('paragraph-evidence',str(path))
    assert cmd('next')['action_type']=='review-packet'
    packets = cmd('continue-episode')['next']['review_packets']
    assert set(packets) == {'narrative','oral','fact','coherence','clean'}
    blind = read(packets['narrative']['first_read'])
    assert 'sources' not in blind and 'outline' not in blind and 'claims' not in blind
    assert read(packets['oral']['packet'])['editor_hints']['summary']['paragraph_count']==5
    assert read(e.state_path)['claims']['C1']['paragraphs']==['P001','P003','P004']
    before=e.state_path.read_bytes()
    assert cmd('script-check')['mode']=='ADVISORY'
    assert before == e.state_path.read_bytes()


def test_repeated_outline_and_false_evidence(draft):
    e = draft
    budget = copy.deepcopy(e.s['chapter_budget'])
    budget['chapters'][1]['transition']='门房退回信件。'
    with pytest.raises(WorkflowError,match='transition'):
        narration.chapters(e,budget)
    e.content('script',script(e))
    m = mapping(e)
    for patch in [dict(sources=['SRC2']), dict(nature='GREETING_CLOSING', claims=[], sources=[]),
                  dict(chapter='CH2'), dict(nature='ALLEGATION')]:
        bad = copy.deepcopy(m)
        bad['paragraphs'][0].update(patch)
        with pytest.raises(WorkflowError):
            narration.import_map(e,bad)
        assert not e.s.get('paragraph_evidence')
    narration.import_map(e,m)
    e.content('timeline',['送信顺序待核'])
    assert runner.action(e)['action_type']=='research-review'
    with pytest.raises(WorkflowError):
        e.review_packet('oral')
    for role in ('evidence','outline'):
        e.stage_review(dict(role=role, input_hash=e.stage_signature(role), reviewer='检查员',
                            evidence='合成测试用', conclusion='PASS', issues=[]))
    with pytest.raises(WorkflowError,match='资料和章节'):
        narration.import_map(e,m)


def test_review_evidence_and_revision(draft):
    e = draft
    e.content('script',script(e))
    m = mapping(e)
    narration.import_map(e,m)
    with pytest.raises(WorkflowError,match='独立'):
        e.stage_review({**e.s['stage_reviews']['outline'],'reviewer':' ＡLICE '})
    for field, value in [('reviewer',' Alice '), ('evidence',' '), ('narration_evidence','已读')]:
        with pytest.raises(WorkflowError):
            e.review({**receipt(e,'oral'),field:value})
    r=receipt(e,'coherence')
    r['checks']['time']='false'
    with pytest.raises(WorkflowError,match='布尔'):
        e.review(r)
    r=receipt(e,'oral')
    r['scores']['oral']['score']=0
    with pytest.raises(WorkflowError,match='零分'):
        e.review(r)
    r=receipt(e,'narrative')
    r['narration_evidence']['turn']['quote']='凭空捏造'
    with pytest.raises(WorkflowError,match='引文'):
        e.review(r)
    old=receipt(e,'narrative')
    e.review(old)
    e.s['minimax_control_plan']={'script_hash':digest(e.s['script']['text'])}
    e.s['direct_audio_policy']={'script_hash':digest(e.s['script']['text'])}
    e.content('script',dict(author='Alice',text=e.s['script']['text'].replace('回家','折返')))
    assert not e.s.get('minimax_control_plan') and not e.s.get('direct_audio_policy')
    assert not e.s['reviews'] and not e.s.get('paragraph_evidence')
    with pytest.raises(WorkflowError):
        narration.import_map(e,m)
    narration.import_map(e,mapping(e))
    with pytest.raises(WorkflowError,match='版本'):
        e.review(old)
    e.s['lock']={'input_hash': e.signature()}
    with pytest.raises(WorkflowError,match='已锁稿'):
        narration.import_map(e,m)
    with pytest.raises(WorkflowError,match='已锁稿'):
        narration.chapters(e,{})


def test_existing_v8_migration_keeps_voice_and_snapshots(tmp_path):
    initialize(tmp_path)
    upgrade(tmp_path)
    path = tmp_path/'00_项目配置/文稿编写规则.json'
    template = tmp_path/'03_规则与模板/长灯说史_文稿结构模板.md'
    template.unlink()
    write(path, {'version': 12, 'voice': '本地语气', 'oral_economy':{'pause_seconds':{'internal':0.5}}})
    old = Episode(tmp_path, new_episode(tmp_path, '历史测试')['episode'])
    before = old.state_path.read_bytes()
    result = upgrade(tmp_path)
    assert '复读' in template.read_text(encoding='utf-8')
    template.write_text('自定义开场', encoding='utf-8')
    assert read(result['backup'])['version']==12
    assert old.state_path.read_bytes()==before
    assert upgrade(tmp_path)['reused']
    assert template.read_text(encoding='utf-8') == '自定义开场'
    new = Episode(tmp_path, new_episode(tmp_path, '新版测试')['episode'])
    rules = new.s['writing_rules']
    assert rules['voice']=='本地语气' and rules['story_editor']['version']==1
    assert 'pause_seconds' not in rules['oral_economy']


def test_check_again_at_lock_and_accept_actionable_failure(draft):
    from test_workflow import issue
    e = draft
    e.content('script',script(e))
    narration.import_map(e,mapping(e))
    r = receipt(e,'coherence')
    r.update(conclusion='FAIL',checks={'time':False},issues=[dict(issue(), quote='信为什么')])
    r.pop('narration_evidence')
    e.review(r)
    assert e.s['issues']['I001']['status']=='OPEN'
    e.review(receipt(e,'oral'))
    e.s['reviews']['oral']['reviewer']=' alice '
    assert any('独立' in item for item in e.blockers(content_only=True))


def test_cannot_pass_below_threshold_or_silently_drop_a_planned_claim(draft):
    e = draft
    e.content('script', script(e))
    narration.import_map(e, mapping(e))
    r = receipt(e, 'oral')
    r['scores']['accuracy']['score'] -= 16
    with pytest.raises(WorkflowError, match='85'):
        e.review(r)
    with pytest.raises(WorkflowError, match='预算'):
        e.content('claim-archive', {'id':'C1','reason':'仍在主线'})
    e.content('claim', {**e.s['claims']['C1'], 'id':'C2', 'text':'旁支'})
    for role in ('evidence','outline'):
        e.stage_review(dict(role=role,input_hash=e.stage_signature(role),reviewer='编辑',
                            evidence='合成测试',conclusion='PASS',issues=[]))
    e.content('claim-archive', {'id':'C2','reason':'删去旁支'})
    assert e.s['claim_archive'][-1]['claim']['text']=='旁支'
    assert 'C2' not in e.s['claims'] and 'SRC1' in e.s['sources']
    assert runner.action(e)['action_type']=='research-review'
