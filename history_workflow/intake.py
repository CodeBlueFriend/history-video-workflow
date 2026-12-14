"""Non-destructive audio intake; decoding is distinct from content and listening."""
import shutil
import subprocess
import time
from pathlib import Path
from .core import digest, duration, file_hash, now, read, require, write
from .layout import episode_directory, ensure_episode_layout

EXTENSIONS = {'.wav', '.mp3', '.m4a', '.flac', '.aac', '.ogg', '.aiff', '.opus'}


def formal_task(episode):
    episode.require_locked()
    from .minimax import check
    require(check(episode)['status'] == 'CURRENT', '先生成当前锁稿 MiniMax 正式稿')
    entry = episode.s['minimax_package']
    mapping = read(episode.path / entry['folder'] / '配音映射.json')
    require(mapping['source_stage'] == 'LOCKED', '草稿不能作为正式配音任务')
    task = {'canonical_narration_hash': digest(episode.s['script']['text']),
            'tts_text_hash': digest([r['spoken'] for r in mapping['paragraphs']]),
            'minimax_package_hash': entry['package_hash'],
            'task_mapping': [{'id': t['id'], 'paragraphs': t['paragraphs'], 'spoken_hash': digest(t['spoken'])} for t in episode.s['audio_tasks']] or [{'id': 'A001', 'paragraphs': [p['id'] for p in episode.s['script']['paragraphs']], 'spoken_hash': digest(episode.s['script']['text'])}],
            'voice_settings': [{'voice': t.get('voice'), 'settings': t.get('settings')} for t in episode.s['audio_tasks']] or [{'voice': None, 'settings': None}],
            'web_support': 'NOT_VERIFIED', 'human_listening_state': 'PENDING'}
    if episode.s.get('timing_contract_version'):
        from .timing import validate_current
        contract = validate_current(episode)
        task['synthesis_hash'] = contract['synthesis_hash']
        if contract.get('basis') in ('DIRECT_FULL_AUDIO_TEXT_ESTIMATE', 'MEASURED_FULL_AUDIO_PENDING_CONTENT_REVIEW'):
            # The user chose one complete MiniMax generation without preview.
            # Keep settings explicitly pending until the full-audio receipt arrives.
            task['settings_status'] = 'PENDING_FULL_GENERATION_RECEIPT'
            if not episode.s['audio_tasks']:
                task['task_mapping'][0]['spoken_hash'] = digest([r['spoken'] for r in mapping['paragraphs']])
        else:
            task['confirmed_settings'] = episode.s['timing_calibration']['settings']
            task['voice_settings'] = [{'voice': task['confirmed_settings']['voice'], 'settings': task['confirmed_settings']}]
            if not episode.s['audio_tasks']: task['task_mapping'][0]['spoken_hash'] = digest([r['spoken'] for r in mapping['paragraphs']])
    task['task_id'] = digest(task)
    if episode.s.get('formal_audio_task') != task:
        episode.s['formal_audio_task'] = task
        episode.save('绑定当前锁稿正式网页配音任务')
    layout = ensure_episode_layout(episode)
    base = Path(layout['directory'])
    # Immutable task manifests, never overwrite user files in the inbox.
    write(base / f'00_制作说明/配音任务_{task["task_id"][:16]}.json', task)
    return {**task, 'inbox': layout['inbox']}


def decode(path):
    require(shutil.which('ffmpeg'), '需要 ffmpeg 完整解码音频，不能仅凭扩展名验收')
    r = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', str(path), '-map', '0:a:0', '-f', 'null', '-'], capture_output=True, text=True)
    require(r.returncode == 0, '音频完整解码失败：' + r.stderr[-1500:])
    return {'result': 'PASS', 'method': 'ffmpeg full decode', 'seconds': duration(path)}


def audio_arrived(episode, mapping=None, stability_seconds=0.2):
    episode.require_locked()
    task = episode.s.get('formal_audio_task')
    require(task and task['canonical_narration_hash'] == digest(episode.s['script']['text']), '缺少当前锁稿正式音频任务；先 minimax-package')
    from .minimax import check
    require(check(episode)['status'] == 'CURRENT' and episode.s['minimax_package']['package_hash'] == task['minimax_package_hash'], '配音任务衍生稿已变化')
    base = episode_directory(episode)
    # Bounded discovery only; historical r directories are never scanned recursively.
    locations = [base / '02_音频素材/待导入', base, base / '01_故事文稿']
    candidates, rejected = [], []
    for location in locations:
        for p in sorted(location.glob('*')):
            if p.is_symlink():
                rejected.append({'file': str(p), 'reason': '符号链接不作自动跨位置收件'})
                continue
            if not p.is_file():
                continue
            if p.name.startswith('.') or p.suffix.lower() in ('.part', '.tmp', '.download', '.crdownload'):
                rejected.append({'file': str(p), 'reason': '临时文件'})
                continue
            if p.suffix.lower() not in EXTENSIONS:
                continue
            if not p.stat().st_size:
                rejected.append({'file': str(p), 'reason': '零字节'})
                continue
            before = (p.stat().st_size, p.stat().st_mtime_ns)
            time.sleep(stability_seconds)
            if before != (p.stat().st_size, p.stat().st_mtime_ns):
                rejected.append({'file': str(p), 'reason': '文件仍在变化'})
                continue
            candidates.append(p)
    require(candidates, '没有可接收音频；临时、零字节或仍变化文件未采用')
    pending = episode.s['audio_tasks'] or task['task_mapping']
    assignments = []
    if mapping:
        require(mapping.get('task_id') == task['task_id'] and mapping.get('confirmed_mapping') is True and mapping.get('evidence'), '需要当前任务与版本对应依据')
        entries = mapping.get('files', [])
        require(entries, '缺少文件映射')
        for entry in entries:
            p = Path(entry['file']).resolve()
            require(p in [x.resolve() for x in candidates], '映射文件不在本集有界收件位置')
            require(entry['id'] in {t['id'] for t in pending}, '未知音频任务编号')
            assignments.append((entry['id'], p))
        require(len({a for a,p in assignments}) == len(assignments) and len({p for a,p in assignments}) == len(assignments), '音频任务或文件映射重复')
        basis = mapping['evidence']
    else:
        require(len(candidates) == 1 and len(pending) == 1, '多份音频或多个任务，须用 --file 提供逐项版本映射；不按最新文件猜测：' + ', '.join(str(p) for p in candidates))
        require(candidates[0].parent == base / '02_音频素材/待导入', '音频放在兼容位置；须用 --file 明确版本对应后复制收取')
        assignments = [(pending[0]['id'], candidates[0])]
        basis = '用户触发 audio-arrived；当前唯一正式任务与稳定 inbox 的唯一文件；内容对应仍待审核'
    results = []
    for aid, p in assignments:
        sha = file_hash(p)
        old = next((r for r in episode.s.get('audio_receipts', []) if r['task_id'] == task['task_id'] and r['id'] == aid and r['original_audio_hash'] == sha), None)
        if old:
            a = episode.s['assets'].get(aid, {})
            require(a.get('sha256') == sha and not a.get('stale'), '旧收件记录与当前素材不同，须显式重新采用')
            episode.verify_file(a)
            dest = base / '02_音频素材/已接收原件' / (sha + p.suffix.lower())
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(episode.path / a['path'], dest)
            require(file_hash(dest) == sha, '桌面已接收原件被修改，不覆盖')
            results.append({**old, 'reused': True})
            continue
        measured = decode(p)
        require(file_hash(p) == sha, '解码期间文件发生变化，未导入')
        data = {'file': str(p), 'id': aid, 'kind': 'audio', 'source': '用户网页配音',
                'rights': (mapping or {}).get('rights', 'USER_PROVIDED_PENDING_RIGHTS_REVIEW'), 'confirmed_mapping': True}
        if not episode.s['audio_tasks']:
            episode.receive_audio(data)
        else:
            episode.asset(data)
        asset = episode.s['assets'][aid]
        require(asset['sha256'] == sha, '复制期间音频发生变化')
        receipt = {'id': aid, 'task_id': task['task_id'], 'canonical_narration_hash': task['canonical_narration_hash'],
                   'tts_text_hash': task['tts_text_hash'], 'task_mapping': basis, 'original_audio_hash': sha,
                   'stored_original_path': asset['path'], 'measured_seconds': measured['seconds'],
                   'synthesis_hash': task.get('synthesis_hash'), 'actual_settings': (mapping or {}).get('actual_settings'), 'decode_result': measured, 'text_alignment_evidence': None, 'human_listening_state': 'PENDING',
                   'received_at': now(), 'source_file': str(p), 'audio_acceptance_id': None}
        write(episode.path / ('03_审核记录/音频收件/' + task['task_id'][:16] + '_' + aid + '_' + sha[:16] + '.json'), receipt)
        episode.s.setdefault('audio_receipts', []).append(receipt)
        episode.save('保存音频原件及收件回执；内容与听审待验')
        dest = base / '02_音频素材/已接收原件' / (sha + p.suffix.lower())
        if dest.exists():
            require(file_hash(dest) == sha, '桌面已接收原件被修改，不覆盖')
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(episode.path / asset['path'], dest)
        results.append(receipt)
    return {'completed': results, 'pending': ['用户可直接人工全轨核对锁稿与音频并确认通过；ASR/机器比对仅作辅助', 'audio-accept'],
            'rejected': rejected, 'visual_started': False}


def accept_audio(episode):
    from .workflow import audio_fingerprint
    from .jobs import visual_tasks
    fingerprint = audio_fingerprint(episode)
    existing = episode.s.get('audio_acceptance')
    if existing and existing['input_hash'] == fingerprint:
        return {'acceptance': existing, 'reused': True, 'next': visual_tasks(episode)}
    episode.s['audio_acceptance'] = {'id': digest({'episode': episode.s['episode'], 'input': fingerprint}),
                                     'input_hash': fingerprint, 'accepted_at': now(),
                                     'seconds': episode.audio_ready()}
    episode.save('当前全音频验收通过；进入视觉队列')
    return {'acceptance': episode.s['audio_acceptance'], 'next': visual_tasks(episode)}


def human_review_audio(episode, data):
    """Record an explicit user full-track pass without requiring ASR evidence.

    The user may review the locked narration against the complete audio directly.
    This preserves separate evidence entries for alignment and listening while
    letting one explicit human review satisfy both checks.
    """
    from .quality import validate_audio
    from .workflow import audio_fingerprint

    episode.require_locked()
    require(data.get('confirmed_by_user') is True, '人工审核快捷验收必须由用户明确确认')
    require(data.get('scope') == 'FULL' and data.get('speed') == 1.0,
            '人工听审须明确覆盖全音轨且为正常倍速')
    declaration = data.get('declaration')
    require(isinstance(declaration, str) and declaration.strip(), '须保存用户原始审核确认语句')
    aid = data.get('asset_id', 'A001')
    asset = episode.s.get('assets', {}).get(aid)
    require(asset and asset.get('kind') == 'audio' and not asset.get('stale'), '当前音频素材不存在或已失效')
    require(asset.get('script_hash') == episode.s['lock']['script_hash'], '音频未绑定当前锁稿')
    from .core import digest, file_hash, inside
    audio_path = inside(episode.path, asset['path'])
    episode.verify_file(asset)
    measured = decode(audio_path)
    narration_hash = digest(episode.s['script']['text'])
    expected = {'audio': asset['sha256'], 'narration': narration_hash}
    evidence_dir = episode.path / '03_审核记录/音频收件'
    evidence_dir.mkdir(parents=True, exist_ok=True)
    version = 1
    while (episode.path / f'03_审核记录/音频收件/用户全程听审声明_{aid}_v{version:03d}.json').exists():
        version += 1
    user_rel = f'03_审核记录/音频收件/用户全程听审声明_{aid}_v{version:03d}.json'
    decode_rel = f'03_审核记录/音频收件/完整解码证据_{aid}_{asset["sha256"][:12]}.json'
    user_path = episode.path / user_rel
    decode_path = episode.path / decode_rel
    write(user_path, {'episode': episode.s['episode'], 'asset_id': aid,
                      'audio_sha256': asset['sha256'], 'narration_sha256': narration_hash,
                      'declared_by': 'USER', 'declaration': declaration.strip(),
                      'method': 'HUMAN', 'scope': 'FULL', 'speed': 1.0,
                      'status': 'USER_CONFIRMED_PASS', 'limitations': []})
    write(decode_path, {'episode': episode.s['episode'], 'asset_id': aid,
                        'audio_sha256': asset['sha256'], **measured})
    user_locator = {'path': user_rel, 'sha256': file_hash(user_path)}
    decode_locator = {'path': decode_rel, 'sha256': file_hash(decode_path)}
    stamp = now()
    common = {'scope': 'FULL', 'checked_at': stamp, 'result': 'PASS',
              'input_hashes': expected, 'limitations': []}
    quality_evidence = [
        {**common, 'check_type': 'audio_decode', 'method': 'MACHINE',
         'tool_or_person': 'ffmpeg full decode', 'evidence_locator': decode_locator},
        {**common, 'check_type': 'audio_alignment', 'method': 'HUMAN',
         'tool_or_person': 'USER full-track review', 'evidence_locator': user_locator},
        {**common, 'check_type': 'human_listening', 'method': 'HUMAN',
         'tool_or_person': 'USER', 'evidence_locator': user_locator, 'speed': 1.0},
    ]
    review = {'id': aid, 'sha256': asset['sha256'],
              'reviewer': '用户人工听审（由 Codex 按用户明确确认登记）',
              'evidence': declaration.strip(),
              'checks': {'no_omission': True, 'no_repeat': True,
                         'no_truncation': True, 'voice_preserved': True},
              'quality_evidence': quality_evidence}
    validate_audio(episode, asset, review)
    episode.verify_asset(review)
    for receipt in reversed(episode.s.get('audio_receipts', [])):
        if receipt.get('id') == aid and receipt.get('original_audio_hash') == asset['sha256']:
            receipt['human_listening_state'] = 'USER_CONFIRMED_PASS'
            receipt['human_listening_evidence'] = user_locator
            receipt['text_alignment_evidence'] = user_locator
            break
    episode.save('用户人工全轨审核通过；人工对应核验替代ASR硬门槛')
    return accept_audio(episode)
