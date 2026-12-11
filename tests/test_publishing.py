from types import SimpleNamespace
import pytest
from history_workflow.core import WorkflowError, read, write
from history_workflow.publishing import build, save_package, check_package


@pytest.fixture
def episode(tmp_path):
    state = {'title': '旧文件夹题名', 'script': {'title': '稿件题名', 'text': '合成故事甲乙丙。'},
             'publication': {'title': '视频标题：相同故事'}}
    return SimpleNamespace(root=tmp_path, path=tmp_path/'episode', s=state,
                           require_locked=lambda: None, save=lambda event: None)


def content():
    return {'subtitle': '一句引出故事的吸引句', 'body': '合成故事正文。', 'short_body': '合成短简介。',
            'content_note': '合成测试素材。', 'tags': ['合成故事'], 'pinned_comment': '合成问题？'}


def test_exact_video_title_in_every_platform_and_separate_subtitle(episode):
    bundle = build(episode, content())
    assert bundle['status'] == 'COPY_READY_FOR_PLATFORM_REVIEW'
    assert all(p['title'] == '视频标题：相同故事' for p in bundle['platforms'].values())
    assert all(p['subtitle'] == content()['subtitle'] for p in bundle['platforms'].values())
    with pytest.raises(WorkflowError, match='逐字一致'):
        build(episode, {**content(), 'title': '未经同意的新标题'})


def test_automatic_package_is_explicit_unfilled_draft(episode):
    bundle = build(episode)
    assert bundle['status'] == 'DRAFT_NEEDS_COPY'
    assert bundle['copy']['body'] == ''
    assert bundle['copy']['content_note'] == ''


def test_versions_preserved_and_file_tamper_detected(episode):
    a = save_package(episode, content())
    b = save_package(episode, {**content(), 'body': '第二版合成文案。'})
    assert a['directory'] != b['directory']
    assert read(episode.path/a['directory']/'发布文案.json')['copy']['body'] == '合成故事正文。'
    assert check_package(episode)['version'] == 2
    write(episode.path/b['files'][0]['path'], '外部改写')
    with pytest.raises(WorkflowError, match='文件缺失或被修改'):
        check_package(episode)


def test_title_edit_invalidates_then_regenerates_without_truncation(episode):
    save_package(episode, content())
    episode.s['publication']['title'] = '新视频标题' * 30
    with pytest.raises(WorkflowError, match='过期'):
        check_package(episode)
    record = save_package(episode)
    bundle = read(episode.path/record['directory']/'发布文案.json')
    assert bundle['title'] == '新视频标题' * 30
    assert bundle['copy']['body'] == content()['body']


def test_script_edit_cannot_silently_reuse_previous_copy(episode):
    save_package(episode, content())
    episode.s['script']['text'] = '另一故事，需要重新提炼文案。'
    with pytest.raises(WorkflowError, match='过期'):
        check_package(episode)
    bundle = build(episode)
    assert bundle['status'] == 'DRAFT_NEEDS_COPY' and bundle['copy']['body'] == ''


def test_unknown_platform_and_invalid_tags_rejected(episode):
    with pytest.raises(WorkflowError):
        build(episode, {**content(), 'tags': ['#历史 故事']})
    write(episode.root/'00_项目配置/发布文案配置.json', {'platforms': ['../../elsewhere']})
    with pytest.raises(WorkflowError, match='平台未知'):
        build(episode, content())


def test_generic_cover_package_includes_verified_legacy_cover_and_detects_tamper(episode):
    from PIL import Image
    from history_workflow.covers import DEFAULTS as COVERS
    from history_workflow.core import file_hash
    episode.s['publication'].update(main_title='主标题',subtitle='副标题')
    episode.s['cover_plan']=COVERS
    episode.s['assets']={}
    for i,(target,spec) in enumerate(COVERS['targets'].items()):
        path=episode.path/f'image{i}.png';path.parent.mkdir(parents=True,exist_ok=True)
        Image.new('RGB',(spec['width'],spec['height'])).save(path)
        old={'LANDSCAPE_16_9':'BILIBILI','LANDSCAPE_4_3':'DOUYIN_LANDSCAPE','PORTRAIT_3_4':'DOUYIN','PORTRAIT_9_16':'PORTRAIT_9_16','XIMALAYA':'XIMALAYA'}[target]
        episode.s['assets'][str(i)]={'kind':'cover','cover_target':old,'main_title':'主标题','subtitle':'副标题',
                                    'path':path.name,'sha256':file_hash(path),'bytes':path.stat().st_size,'width':spec['width'],'height':spec['height'],'review':True}
    record=save_package(episode,content()); folder=episode.path/record['directory']
    files=list((folder/'封面').glob('*.png'))
    assert len(files)==5 and sum('通用' in f.name for f in files)==4
    assert (folder/'封面/喜马拉雅封面_1080x1080.png').exists()
    assert '待制作/核验' not in (folder/'发布资料汇总.md').read_text()
    files[0].write_bytes(b'changed')
    with pytest.raises(WorkflowError,match='文件缺失或被修改'):check_package(episode)


def test_monetization_rules_bound_to_package_never_assume_account_eligibility(episode):
    from datetime import datetime, timezone
    path=episode.root/'00_项目配置/平台收益计划索引.json'
    index={'checked_at':datetime.now(timezone.utc).isoformat(),
           'platforms':{'TOUTIAO':{'program':'合成测试计划','summary':'先核账号权益'}}}
    write(path,index)
    record=save_package(episode,content())
    bundle=read(episode.path/record['directory']/'发布文案.json')
    reports=bundle['tag_analysis']['monetization']['platforms']
    assert len(reports)==10
    assert all(v['account_status']=='NOT_VERIFIED' and v['revenue_estimate'] is None for v in reports.values())
    assert reports['TOUTIAO']['review_status']=='RECENT_PUBLIC_RESEARCH_ACCOUNT_REVIEW_REQUIRED'
    assert reports['DOUYIN']['review_status']=='PUBLIC_RULE_RECHECK_REQUIRED'
    text=(episode.path/record['directory']/'发布资料汇总.md').read_text()
    assert '合成测试计划' in text and '本账号资格：NOT_VERIFIED' in text
    index['platforms']['TOUTIAO']['summary']='合成新规则'
    write(path,index)
    with pytest.raises(WorkflowError,match='过期'):check_package(episode)


def test_monetization_stale_and_naive_dates_are_not_current(episode):
    from history_workflow.monetization import snapshot
    path=episode.root/'00_项目配置/平台收益计划索引.json'
    for stamp in ('2020-01-01T00:00:00+00:00','2026-10-29','invalid'):
        write(path,{'checked_at':stamp,'platforms':{'TOUTIAO':{'program':'测试'}}})
        result=snapshot(episode.root,['TOUTIAO'])
        assert result['fresh'] is False
        assert result['platforms']['TOUTIAO']['review_status']=='PUBLIC_RULE_RECHECK_REQUIRED'


def test_explicit_draft_preserves_lock_gate_and_marks_pending(episode):
    def blocked():
        raise WorkflowError('需要锁稿')
    episode.require_locked = blocked
    episode.s['status'] = 'DRAFTING'
    with pytest.raises(WorkflowError, match='锁稿'):
        save_package(episode, content())
    record = save_package(episode, content(), draft=True)
    assert record['draft'] and record['status'] == 'COPY_PREPARED_SCRIPT_REVIEW_PENDING'
    assert check_package(episode)['version'] == record['version']
    assert episode.s['status'] == 'DRAFTING'
    episode.s['script']['text'] = '变化后的稿件'
    with pytest.raises(WorkflowError, match='过期'):
        check_package(episode)
