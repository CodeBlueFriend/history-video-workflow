"""Fail closed on missing/stale actual encoded motion samples before full rendering."""
import hashlib
import json
from pathlib import Path


def require_motion_gate(report_path, expected_fingerprint, clip_dir):
    path = Path(report_path)
    if not path.exists():
        raise ValueError('整片渲染被阻止：缺少连续帧运动短样片核验')
    data = json.loads(path.read_text())
    if not data.get('pass') or data.get('fingerprint') != expected_fingerprint:
        raise ValueError('整片渲染被阻止：运动核验失败或输入已变化')
    samples = data.get('samples', [])
    if len(samples) < 12 or {r.get('phase') for r in samples} != {'start', 'middle', 'end'}:
        raise ValueError('整片渲染被阻止：短样片未覆盖起步、中段和收尾')
    scenes = {r.get('scene') for r in samples}
    if len(scenes) < 4 or any({r.get('phase') for r in samples if r.get('scene') == scene} != {'start', 'middle', 'end'} for scene in scenes):
        raise ValueError('整片渲染被阻止：至少四镜须各自覆盖三个运动阶段')
    for row in samples:
        if not (row.get('pass') and row.get('frames', 0) >= 90
                and row.get('minimum_tracked_points', 0) >= 30
                and row.get('p95_residual_px', 999) < .12
                and row.get('p95_jitter_px', 999) < .15):
            raise ValueError('整片渲染被阻止：实际像素运动不达标')
        clip = Path(clip_dir) / (row['scene'] + '_preflight_' + row['phase'] + '.mp4')
        if not clip.exists() or hashlib.sha256(clip.read_bytes()).hexdigest() != row.get('clip_sha256'):
            raise ValueError('整片渲染被阻止：短样片文件缺失或已变化')
    return data
