"""Separate video acceptance, copy readiness and complete local deliverables."""
from .core import WorkflowError, digest, file_hash, inside, require, write
from .workflow import video_is_accepted, covers_ready


def readiness(episode):
    from .publishing import build, check_package, DEFAULT_PLATFORM_IDS
    from .articles import check_article
    missing, artifacts = [], []
    video = video_is_accepted(episode)
    if not video: missing.append('当前视频最终验收')
    visual = covers_ready(episode)['status'] == 'COMPLETE'
    if not visual: missing.append('当前五套封面')
    copy_ready = article_ready = False
    try:
        bundle = build(episode)
        copy_ready = bundle['status'] == 'COPY_READY_FOR_PLATFORM_REVIEW'
        if not copy_ready: missing.append('完整平台文案')
        require(set(bundle['platforms']) == set(DEFAULT_PLATFORM_IDS), '10平台文案不完整')
        pack = check_package(episode)
        artifacts += pack['files']
        # Validate required files, even when an edited manifest omits them.
        base = pack['directory']
        names = ['发布资料汇总.md', '发布文案.json']
        names += ['封面/' + t['filename'] for t in bundle['covers']['targets'].values()]
        names += ['今日头条文字版/' + n for n in ('今日头条文字版.md', '今日头条文字版.html', '文章数据.json')]
        listed = {x['path'] for x in pack['files']}
        for name in names:
            relative = base + '/' + name
            require(relative in listed and inside(episode.path, relative).is_file(), '整包必交文件缺失：' + name)
        revenues = bundle['tag_analysis']['monetization']
        require(revenues.get('checked_at') and revenues.get('fresh') and all(p['public_plan'] for p in revenues['platforms'].values()), '收益公开规则资料缺失或需每周复核；账号权益保持 NOT_VERIFIED')
    except (WorkflowError, OSError, KeyError) as exc:
        missing.append(str(exc))
    try:
        article = check_article(episode)
        artifacts += article['files']
        article_ready = True
    except (WorkflowError, OSError, KeyError) as exc:
        missing.append(str(exc))
    for key in ('video', 'project'):
        asset = (episode.s.get('export') or {}).get(key)
        if asset:
            artifacts.append(asset)
    current_binding = None
    if episode.s.get('export'):
        from .quality import binding
        current_binding = binding(episode)
    for record in episode.s.get('quality_evidence', []):
        if record.get('input_hashes') == current_binding:
            if isinstance(record.get('evidence_locator'), dict):
                artifacts.append(record['evidence_locator'])
            artifacts += list(record.get('artifacts', {}).values())
    docs = episode.s.get('documents', [])
    if not docs or docs[-1]['stage'] != 'FINAL' or docs[-1]['input_hash'] != episode.production_hash():
        missing.append('当前最终剪辑文档')
    else:
        artifacts += docs[-1]['files']
    for item in artifacts:
        try: episode.verify_file(item)
        except (WorkflowError, OSError) as exc: missing.append(str(exc))
    return {'episode_id': episode.s['episode'], 'copy_ready': copy_ready, 'visual_complete': visual,
            'video_accepted': video, 'article_ready': article_ready,
            'local_delivery_ready': not missing, 'missing_items': missing,
            'required_artifacts': ['最终视频', '五套封面', '十平台文案', '收益资料', '今日头条文章三格式', '最终剪辑文档', '独立SRT及逐卡/字体/视听证据'],
            'files': artifacts, 'publishing': 'NOT_PUBLISHED'}


def stable_export(episode, files):
    """Versioned files in stable folders; no existing user file is overwritten."""
    import shutil
    from pathlib import Path
    from .layout import ensure_episode_layout
    base = Path(ensure_episode_layout(episode)['directory'])
    mapping = {'02_故事文稿': '01_故事文稿/口播定稿', '02_文稿': '01_故事文稿/MiniMax配音稿',
               '04_素材/音频': '02_音频素材/已接收原件', '04_素材/图片': '03_分镜图片/原图',
               '04_素材/封面': '04_发布资料/封面', '05_AI剪辑交接包/剪辑文档': '05_剪辑资料/剪辑文档',
               '05_AI剪辑交接包/字幕': '05_剪辑资料/字幕', '08_发布包': '04_发布资料/平台文案',
               '07_成片': '06_视频成片/正式' if video_is_accepted(episode) else '06_视频成片/预览',
               '04_素材/导出原件': '06_视频成片/正式' if video_is_accepted(episode) else '06_视频成片/预览',
               '04_素材/工程原件': '05_剪辑资料/工程说明'}
    packaged_cover_hashes = {sha for relative, sha in files.items()
                             if relative.startswith('08_发布包/') and '/封面/' in relative}
    copied = []
    for relative, sha in files.items():
        if relative.startswith('04_素材/封面/') and sha in packaged_cover_hashes:
            continue
        source = inside(episode.path, relative)
        destination = '08_资料与创作说明'
        for prefix, folder in mapping.items():
            if relative.startswith(prefix + '/'):
                destination = folder
                break
        if '今日头条文字版/' in relative: destination = '07_文章资料/今日头条'
        if source.suffix.lower() == '.srt': destination = '05_剪辑资料/字幕'
        for target, spec in (episode.s.get('cover_plan') or {}).get('targets', {}).items():
            if Path(relative).name == spec['filename']:
                destination = '04_发布资料/封面/' + spec['ratio'].replace(':', '比')
        name = source.stem + '_' + sha[:16] + source.suffix
        dest = inside(base, destination + '/' + name)
        if dest.exists():
            require(file_hash(dest) == sha, '稳定目录用户文件已修改，不覆盖：' + str(dest))
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)
            require(file_hash(dest) == sha, '稳定目录副本校验失败')
        copied.append({'path': str(dest), 'sha256': sha})
    return {'directory': str(base), 'files': copied}
