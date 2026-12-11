"""Read-only legacy inventory. No statuses, reviews or files are adopted here."""
from pathlib import Path
from .core import file_hash, duration, now

MEDIA = {'.mp4', '.mov', '.wav', '.mp3', '.m4a', '.flac', '.png', '.jpg', '.jpeg', '.srt'}


def reconcile(episode):
    records = {}
    def inspect(path, origin):
        path = Path(path)
        key = str(path.resolve())
        if key in records:
            records[key]['origins'].append(origin)
            return
        row = {'path': key, 'origins': [origin], 'exists': path.is_file()}
        records[key] = row
        if not path.is_file():
            return
        row.update(bytes=path.stat().st_size, sha256=file_hash(path))
        try:
            if path.suffix.lower() in {'.mp4', '.mov', '.wav', '.mp3', '.m4a', '.flac'}:
                row['measured_seconds'] = duration(path, video=path.suffix.lower() in {'.mp4', '.mov'})
                row['in_episode_range'] = episode.s['range'][0] <= row['measured_seconds'] <= episode.s['range'][1]
            elif path.suffix.lower() in {'.png', '.jpg', '.jpeg'}:
                from PIL import Image
                with Image.open(path) as image:
                    row['dimensions'] = list(image.size)
        except Exception as exc:
            row['measurement_error'] = str(exc)
    def walk(value, trail):
        if isinstance(value, dict):
            for k,v in value.items(): walk(v, trail + '.' + k)
        elif isinstance(value, list):
            for i,v in enumerate(value): walk(v, trail + '.' + str(i))
        elif isinstance(value, str) and not value.startswith(('http:', 'https:')) and len(value) < 2000:
            p = Path(value)
            if p.suffix.lower() in MEDIA or (p.is_absolute() and p.exists()):
                p = p if p.is_absolute() else episode.path / p
                if p.is_dir():
                    for f in p.rglob('*'):
                        if f.is_file() and f.suffix.lower() in MEDIA: inspect(f, trail)
                else:
                    inspect(p, trail)
    walk(episode.s.get('chatcut', {}), 'chatcut')
    for f in episode.path.rglob('*'):
        if f.is_file() and f.suffix.lower() in MEDIA:
            inspect(f, 'workspace_inventory')
    from .workflow import derive
    return {'episode': episode.s['episode'], 'reconciled_at': now(), 'mode': 'READ_ONLY_NOT_MIGRATED',
            'state_sha256': file_hash(episode.state_path), 'core': {k: episode.s.get(k) for k in ('revision', 'status', 'range', 'lock', 'accepted')},
            'next_action': derive(episode), 'external_claims': episode.s.get('chatcut', {}),
            'files': list(records.values()), 'pending': ['版本对应与实际审核证据逐项采用', '真实全片通看与听审', '不降低本集目标时长'],
            'note': '可访问文件已哈希和测量；文件存在不证明审核通过。未采用、未删除、未重做任何媒体。'}


def adopt(episode, data):
    """Adopt only explicitly mapped current files through the normal gates."""
    from .core import require, read, digest, WorkflowError
    report_path = Path(data['reconciliation_file'])
    require(file_hash(report_path) == data.get('reconciliation_sha256'), '对账报告哈希不匹配')
    report = read(report_path)
    require(report['episode'] == episode.s['episode'] and report['mode'] == 'READ_ONLY_NOT_MIGRATED', '对账报告不属于本集')
    require(data.get('mapping_evidence') and data.get('input_hash') == episode.signature(), '需当前版本对应依据，不能从旧状态补造审核')
    assets = data.get('assets', [])
    require(assets, '缺少显式采用清单')
    completed, failed = [], []
    for item in assets:
        try:
            source = Path(item['file']).resolve()
            found = next((r for r in report['files'] if r['path'] == str(source) and r.get('sha256') == file_hash(source)), None)
            require(found, '文件不在对账报告或已变化')
            existing = episode.s['assets'].get(item['id'])
            if existing and existing['sha256'] == found['sha256'] and not existing.get('stale'):
                episode.verify_file(existing)
                completed.append({'id': item['id'], 'reused': True})
            else:
                episode.asset(item)  # Includes current lock, mapping and audio guard.
                completed.append({'id': item['id'], 'sha256': found['sha256'], 'review': 'PENDING'})
        except (WorkflowError, OSError, KeyError) as exc:
            failed.append({'id': item.get('id'), 'error': str(exc)})
    receipt = {'operation_id': data.get('operation_id') or digest(data), 'completed': completed,
               'failed': failed, 'pending': [i['id'] for i in failed], 'mapping_evidence': data['mapping_evidence'],
               'reconciliation_sha256': data['reconciliation_sha256'], 'resume_action': 'legacy-adopt', 'time': now()}
    episode.s.setdefault('migration_receipts', []).append(receipt)
    episode.save('采用已对账旧素材；未补造任何审核')
    return receipt
