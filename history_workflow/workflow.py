"""Shared evidence gates. Derived views never modify production state."""
from .core import WorkflowError, digest, file_hash, inside, require


def writer_ready(episode):
    from .editorial import enabled, chapter_checks
    if enabled(episode.s):
        budget = episode.s.get('chapter_budget') or {}
        require(budget.get('chapters') and budget.get('outline_hash') == digest(episode.s.get('outline')),
                '先登记当前提纲的章节预算')
        chapter_checks(budget)
    # A user may explicitly waive the separate pre-writing human review for a
    # single episode. Keep this distinct from PASS: bind the waiver to the
    # exact evidence and outline signatures so any later edit invalidates it.
    waiver = episode.s.get('stage_review_waiver') or {}
    if waiver:
        require(waiver.get('authorized_by') == 'USER'
                and waiver.get('authorization_text')
                and waiver.get('reason')
                and waiver.get('evidence_signature') == episode.stage_signature('evidence')
                and waiver.get('outline_signature') == episode.stage_signature('outline'),
                '单集前置审核豁免无效或对应资料/提纲已变化')
        require(episode.s.get('sources') and episode.s.get('claims') and episode.s.get('outline'),
                '豁免不代替实际来源、主张与提纲')
        return
    for role in ('evidence', 'outline'):
        r = episode.s.get('stage_reviews', {}).get(role, {})
        require(r.get('conclusion') == 'PASS' and r.get('input_hash') == episode.stage_signature(role),
                role + ' 当前前置审核未通过，不能开始正式写稿')


def audio_fingerprint(episode):
    episode.audio_ready()
    payload = {'narration': digest(episode.s['script']['text']),
                   'tasks': episode.s['audio_tasks'],
                   'audio': {t['id']: episode.s['assets'][t['id']] for t in episode.s['audio_tasks']}}
    if episode.s.get('timing_contract_version'):
        from .timing import projection_hash
        payload['projection'] = projection_hash(episode.s)
    return digest(payload)


def require_audio(episode):
    # One-off user-directed override for a complete recording explicitly accepted
    # by the user after confirming full-track listening. Bind it to both the
    # current script and immutable audio bytes; ordinary runs still use audio_ready.
    override = episode.s.get('user_audio_acceptance') or {}
    if override.get('status') == 'USER_ACCEPTED_AS_AUDIO_ACCEPTANCE':
        from pathlib import Path
        from .intake import decode
        p = Path(override.get('audio_path', ''))
        require(override.get('script_hash') == digest(episode.s['script']['text']), '用户授权音频对应旧稿')
        require(p.is_file() and file_hash(p) == override.get('audio_sha256'), '用户授权音频文件缺失或哈希变化')
        measured = decode(p)
        require(abs(measured['seconds'] - override.get('duration_seconds', -1)) < 0.01 and override.get('human_listening') == 'USER_CONFIRMED_COMPLETE', '用户授权音频听审或实测时长回执不符')
        require(episode.s['range'][0] <= measured['seconds'] <= episode.s['range'][1], '用户授权音频不在本集目标时长范围')
        return {'status':'USER_ACCEPTED_OVERRIDE','script_hash':override['script_hash'],'audio_sha256':override['audio_sha256'],'seconds':measured['seconds'],'input_hash':digest(override)}
    fingerprint = audio_fingerprint(episode)
    acceptance = episode.s.get('audio_acceptance') or {}
    require(acceptance.get('input_hash') == fingerprint, '当前音频验收未完成或已失效；运行 audio-accept，不能启动视觉生产')
    return acceptance


def covers_ready(episode):
    from .covers import delivery_status, DEFAULTS, ALIASES
    from .publishing import video_title
    from PIL import Image
    report = delivery_status(episode.s)
    for target, item in report['targets'].items():
        valid = []
        for aid in item['asset_ids']:
            a = episode.s['assets'][aid]
            try:
                episode.verify_file(a)
                require(a.get('publication_title') == video_title(episode.s), '封面未绑定当前标题')
                require(isinstance(a['review'], dict) and a['review'].get('sha256') == a['sha256'], '封面审核须有当前版本证据，旧布尔值不能放行')
                with Image.open(inside(episode.path, a['path'])) as image:
                    require(image.size == (item['width'], item['height']), '封面实际尺寸不符')
                from .covers import validate
                validate(episode.s.get('cover_plan') or DEFAULTS, target, item['width'], item['height'], inside(episode.path, a['path']).stat().st_size)
                valid.append(aid)
            except (WorkflowError, OSError, KeyError):
                pass
        item.update(asset_ids=valid, ready=bool(valid))
    report['ready_count'] = sum(x['ready'] for x in report['targets'].values())
    correct_targets = {ALIASES.get(k, k) for k in report['targets']} == set(DEFAULTS['targets'])
    report['status'] = 'COMPLETE' if report['ready_count'] == len(DEFAULTS['targets']) and correct_targets else 'INCOMPLETE'
    return report


def require_covers(episode):
    if episode.s.get('production_kind') == 'SAMPLE':
        require(any(a.get('kind') == 'cover' and a.get('review') and not a.get('stale') for a in episode.s['assets'].values()), '缺少已独立审核封面')
    else:
        require(covers_ready(episode)['status'] == 'COMPLETE', '全部必交封面尚未通过尺寸、文件、当前标题及逐套审核')


def video_is_accepted(episode):
    """Never trust a status label, including an old FINAL_ACCEPTED label."""
    s = episode.s
    a, export = s.get('accepted'), s.get('export')
    if not a or not export:
        return False
    try:
        episode.require_locked()
        require_audio(episode)
        require_covers(episode)
        require(export['input_hash'] == episode.production_hash(), '成片输入已失效')
        require(a.get('input_hash') == export['input_hash'] and a.get('video_hash') == export['video']['sha256'], '验收版本已失效')
        require(s['range'][0] <= export['seconds'] <= s['range'][1], '成片时长不符')
        for item in [export['video'], export.get('project')]:
            if item:
                episode.verify_file(item)
        for asset in s['assets'].values():
            if not asset.get('stale'):
                episode.verify_file(asset)
        if s.get('production_kind') != 'SAMPLE':
            from .quality import validate_final
            validate_final(episode, a)
        return True
    except (WorkflowError, OSError, KeyError, TypeError, AttributeError):
        return False


def derive(episode):
    s = episode.s
    phase, action, blockers = 'RESEARCH_AND_OUTLINE', 'stage-packet', []
    try:
        episode.require_locked()
    except (WorkflowError, KeyError) as exc:
        blockers.append(str(exc))
        from .editorial import enabled
        if enabled(s):
            try:
                writer_ready(episode)
            except WorkflowError as error:
                blockers = [str(error)]
            else:
                phase, action, blockers = 'SCRIPT_REVIEW', 'writer-task', []
                if s.get('script'):
                    from .narration import validate_map
                    try:
                        validate_map(episode)
                    except WorkflowError as error:
                        action, blockers = 'paragraph-evidence', [str(error)]
                    else:
                        blockers = episode.blockers(content_only=True)
                        if blockers:
                            action = 'review-packet'
                        elif not (s.get('timing_calibration') or s.get('direct_audio_policy') or s.get('user_audio_acceptance')):
                            action = 'timing-calibrate'
                        else:
                            blockers = episode.blockers()
                            action = 'timing' if blockers else 'lock'
        elif s.get('script'):
            phase, action = 'SCRIPT_REVIEW', 'review-packet'
        else:
            try:
                writer_ready(episode)
                phase, action = 'SCRIPT_REVIEW', 'writer-task'
            except WorkflowError as error:
                blockers.append(str(error))
    else:
        phase, action = 'WAITING_USER_AUDIO', 'minimax-package'
        if s.get('formal_audio_task'):
            action = 'audio-arrived'
        if any(a.get('kind') == 'audio' and not a.get('stale') for a in s.get('assets', {}).values()):
            phase, action = 'AUDIO_IMPORT_REVIEW', 'verify-asset'
        try:
            require_audio(episode)
        except (WorkflowError, KeyError, OSError) as error:
            blockers.append(str(error))
        else:
            phase, action = 'VISUAL_PRODUCTION', 'visual-tasks'
            if s.get('plan'):
                try:
                    episode.coverage()
                    require_covers(episode)
                    phase, action = 'EDIT_READY_AND_EDITING', 'handoff'
                except (WorkflowError, OSError, KeyError) as error:
                    blockers.append(str(error))
            export = s.get('export')
            if export and export.get('input_hash') == episode.production_hash():
                phase, action = 'PREVIEW_REVIEW', 'quality-evidence'
            if video_is_accepted(episode):
                phase, action = 'ARTICLE_AND_LOCAL_PACKAGE', 'article-package'
                from .delivery import readiness
                delivery = readiness(episode)
                if delivery['local_delivery_ready']:
                    phase, action = 'LOCAL_DELIVERY_READY', 'deliver'
                else:
                    blockers.extend(delivery['missing_items'])
    return {'episode_id': s['episode'], 'phase': phase, 'action_type': action,
            'reason': '按当前文件与版本证据派生；旧外部状态不作验收',
            'allowed': True, 'blocked_by': blockers, 'required_inputs': blockers,
            'input_paths': [str(episode.state_path)], 'output_paths': [],
            'completion_condition': '所列动作产生当前版本的真实产物和验收记录', 'resume_on': action}


def project_status(episode):
    """Compatibility projection; no independent lifecycle authority."""
    phase = derive(episode)['phase']
    return {'RESEARCH_AND_OUTLINE': 'RESEARCHING', 'SCRIPT_REVIEW': 'REVIEWING',
            'WAITING_USER_AUDIO': 'WAITING_WEB_AUDIO', 'AUDIO_IMPORT_REVIEW': 'AUDIO_REVIEW',
            'VISUAL_PRODUCTION': 'VISUAL_PRODUCTION', 'EDIT_READY_AND_EDITING': 'WAITING_AI_EDIT',
            'PREVIEW_REVIEW': 'PREVIEW_REVIEW', 'ARTICLE_AND_LOCAL_PACKAGE': 'FINAL_ACCEPTED',
            'LOCAL_DELIVERY_READY': 'FINAL_ACCEPTED'}[phase]
