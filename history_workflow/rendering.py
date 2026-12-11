"""Fail-closed short-sample and full-render controls for new episodes."""
from __future__ import annotations
import re
import uuid
from pathlib import Path

from .core import WorkflowError, digest, now, require
from .workflow import require_audio

SETTINGS = ('resolution', 'frame_rate', 'video_codec', 'quality', 'audio_policy')
SAMPLE_CHECKS = ('picture', 'captions', 'motion', 'audio', 'compatibility', 'size_estimate')
REASONS = ('INITIAL', 'USER_CHANGED_SPECS', 'QUALITY_FAILURE', 'FAILED_RENDER')


def profile_input_hash(episode):
    return episode.production_hash()


def set_profile(episode, data):
    episode.require_locked()
    require_audio(episode)
    current = profile_input_hash(episode)
    settings = data.get('settings')
    require(isinstance(settings, dict) and all(settings.get(k) not in (None, '') for k in SETTINGS),
            '渲染档位必须明确分辨率、帧率、编码器、质量参数和音频策略')
    require(re.fullmatch(r'\d{3,4}x\d{3,4}', str(settings['resolution'])), '分辨率须使用例如1280x720的格式')
    require(isinstance(settings['frame_rate'], (int, float)) and not isinstance(settings['frame_rate'], bool)
            and 1 <= settings['frame_rate'] <= 120, '帧率必须在1—120之间')
    if episode.s.get('timing_contract_version'):
        from .timing import policy
        require(settings['audio_policy'] == policy(episode.s), '渲染音频策略须与冻结时长策略一致')
    checks = data.get('checks')
    require(isinstance(checks, dict) and all(checks.get(k) is True for k in SAMPLE_CHECKS),
            '短样片必须逐项通过画面、字幕、运动、音频、兼容性和体积评估')
    require(data.get('reviewer') and data.get('notes'), '短样片须记录复核人和结论')
    sample_path = Path(data.get('sample_file', '')).expanduser().resolve()
    require(sample_path.is_file() and sample_path.stat().st_size > 0, '短样片文件不存在或为空')
    from .core import duration
    sample_seconds = duration(sample_path, video=True)
    require(5 <= sample_seconds <= 90, '规格样片须为5—90秒，避免用全片导出代替低成本预检')
    sample = episode.copy_asset(sample_path, '制作预算/导出样片')
    content = {'input_hash': current, 'settings': settings, 'sample': sample,
               'sample_seconds': sample_seconds, 'checks': checks,
               'reviewer': data['reviewer'], 'notes': data['notes']}
    fingerprint = digest(content)
    previous = episode.s.get('render_profile')
    if previous and previous.get('fingerprint') == fingerprint:
        episode.verify_file(sample)
        return {**previous, 'reused': True}
    attempts = episode.s.get('render_attempts', [])
    if previous:
        require(data.get('change_reason') in ('USER_CHANGED_SPECS', 'QUALITY_FAILURE') and data.get('change_notes'),
                '修改已冻结的渲染规格须记录原因与说明')
    if any(item['state'] == 'RUNNING' for item in attempts):
        raise WorkflowError('全片渲染仍有进行中的执行权；先登记完成或失败回执，再修改规格')
    version = len(episode.s.get('render_profile_history', [])) + 1
    record = {**content, 'version': version, 'fingerprint': fingerprint,
              'change_reason': data.get('change_reason', 'INITIAL'),
              'change_notes': data.get('change_notes'), 'created_at': now()}
    episode.s.setdefault('render_profile_history', []).append(record)
    episode.s['render_profile'] = record
    episode.save('冻结最终渲染规格与短样片证据')
    return record


def start(episode, data):
    profile = episode.s.get('render_profile')
    require(profile and profile.get('input_hash') == profile_input_hash(episode), '缺少当前版本已冻结的渲染规格与短样片验收')
    episode.verify_file(profile['sample'])
    require(profile['fingerprint'] == digest({k: profile[k] for k in
            ('input_hash', 'settings', 'sample', 'sample_seconds', 'checks', 'reviewer', 'notes')}),
            '渲染规格指纹不匹配')
    reason = data.get('reason')
    require(reason in REASONS and data.get('notes'), '全片渲染须给出原因和说明')
    if reason != 'INITIAL':
        require(data.get('evidence'), '规格变更、质量失败或渲染重试须关联依据')
    attempts = episode.s.setdefault('render_attempts', [])
    require(not any(a['state'] == 'RUNNING' for a in attempts), '已有全片渲染运行中')
    prior = [a for a in attempts if a['profile_fingerprint'] == profile['fingerprint']]
    if not prior:
        expected = ('INITIAL' if not attempts else
                    'QUALITY_FAILURE' if profile.get('change_reason') == 'QUALITY_FAILURE' else
                    'USER_CHANGED_SPECS')
        require(reason == expected, '当前渲染规格首次执行原因无效；有历史渲染时须标记规格变更')
    elif prior[-1]['state'] == 'SUCCEEDED':
        require(reason == 'QUALITY_FAILURE', '相同规格已有成功全片导出；禁止重复渲染')
    elif prior[-1]['state'] == 'FAILED':
        require(reason == 'FAILED_RENDER', '失败渲染恢复须标记FAILED_RENDER')
    attempt = {'render_attempt_id': uuid.uuid4().hex, 'profile_fingerprint': profile['fingerprint'],
               'profile_version': profile['version'], 'reason': reason, 'notes': data['notes'],
               'state': 'RUNNING', 'started_at': now()}
    attempts.append(attempt)
    episode.save('领取全片渲染执行权 ' + attempt['render_attempt_id'])
    return attempt


def abort(episode, data):
    attempt = next((a for a in episode.s.get('render_attempts', [])
                    if a['render_attempt_id'] == data.get('render_attempt_id')), None)
    require(attempt and attempt['state'] == 'RUNNING', '无此运行中全片渲染任务')
    require(data.get('reason') and data.get('evidence'), '失败/取消回执须记录原因与证据')
    attempt.update(state='FAILED', finished_at=now(), failure_reason=data['reason'], failure_evidence=data['evidence'])
    episode.save('登记全片渲染失败回执 ' + attempt['render_attempt_id'])
    return attempt


def validate_export(episode, data):
    require(episode.s.get('efficiency_policy', {}).get('export_profile_required') is True,
            '本集未启用渲染档位门禁')
    profile = episode.s.get('render_profile')
    require(profile and profile.get('input_hash') == profile_input_hash(episode), '渲染档位已失效或缺失')
    require(data.get('settings') == profile['settings'], '实际全片导出设置与冻结规格不符')
    attempt = next((a for a in episode.s.get('render_attempts', [])
                    if a['render_attempt_id'] == data.get('render_attempt_id')), None)
    require(attempt and attempt['state'] == 'RUNNING' and attempt['profile_fingerprint'] == profile['fingerprint'],
            '全片导出须绑定当前活动渲染执行权')
    return attempt


def complete(episode, data, video):
    attempt = validate_export(episode, data)
    attempt.update(state='SUCCEEDED', finished_at=now(), video_sha256=video['sha256'])
    return attempt
