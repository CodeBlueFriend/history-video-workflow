"""Evidence records bind method, scope and actual files; booleans are insufficient."""
from .core import digest, require

FINAL_TYPES = ('media', 'audio', 'subtitles', 'font', 'motion', 'boundaries', 'full_playback', 'human_listening', 'archive_restore')


def binding(episode):
    export = episode.s.get('export') or {}
    return {'production': episode.production_hash(), 'video': export.get('video', {}).get('sha256')}


def validate_record(episode, record, expected):
    for key in ('check_type', 'method', 'scope', 'tool_or_person', 'checked_at', 'evidence_locator', 'result', 'input_hashes'):
        require(record.get(key), '质量证据缺少 ' + key)
    require('limitations' in record, '质量证据须声明限制（无则空列表）')
    require(record['input_hashes'] == expected, '质量证据未绑定当前输入')
    require(record['result'] == 'PASS', '质量检查未通过')
    locator = record['evidence_locator']
    require(isinstance(locator, dict) and locator.get('path') and locator.get('sha256'), '证据须为已归档文件及哈希')
    episode.verify_file(locator)
    if record['check_type'] in ('full_playback', 'human_listening'):
        require(record['method'] == 'HUMAN' and record['scope'] == 'FULL' and record.get('speed') == 1,
                '正常速度全片通看/听审必须记录真人、FULL范围、speed=1；抽帧与机器比对不能代填')
    if record['check_type'] == 'subtitles':
        require(record['scope'] == 'ALL_CARDS' and record.get('checks', {}).get('text') is True
                and record.get('checks', {}).get('segmentation') is True and record.get('checks', {}).get('timing') is True,
                '字幕需逐卡全文、断句与时段核对')
    if record['check_type'] == 'font':
        settings = episode.s.get('editing_defaults', {})
        font = dict(settings.get('captions', {}))
        font.update(settings.get('episode_overrides', {}).get(episode.s.get('episode'), {}))
        font.update(episode.s.get('editing_overrides', {}).get('captions', {}))
        require(font.get('font_family') and record.get('actual_font') == font['font_family'] and record.get('matches_approved_font') is True, '实际字体未匹配本集批准字体；不能只填参数通过')


def register(episode, record):
    require(record.get('check_type') in FINAL_TYPES, '未知质量检查类型')
    require(episode.s.get('export'), '先登记当前实际导出')
    validate_record(episode, record, binding(episode))
    episode.s.setdefault('quality_evidence', []).append(record)
    episode.s['accepted'] = None
    return episode.save('登记质量证据 ' + record['check_type'])


def validate_final(episode, data):
    expected = binding(episode)
    records = {r['check_type']: r for r in episode.s.get('quality_evidence', []) if r.get('input_hashes') == expected}
    for kind in FINAL_TYPES:
        require(kind in records, '缺少当前质量证据：' + kind)
        validate_record(episode, records[kind], expected)
        linked = records[kind].get('artifacts', {})
        required = {'subtitles': ('srt', 'caption_cards'), 'font': ('render_font_log',), 'motion': ('render_samples',), 'boundaries': ('boundary_report',), 'archive_restore': ('restore_report',)}.get(kind, ())
        for name in required:
            require(linked.get(name), kind + ' 缺少关联产物哈希：' + name)
            episode.verify_file(linked[name])
    require(data.get('quality_evidence_hash') == digest(records), '最终验收未绑定当前逐项质量证据')


def validate_audio(episode, asset, review):
    expected = {'audio': asset['sha256'], 'narration': digest(episode.s['script']['text'])}
    records = {r['check_type']: r for r in review.get('quality_evidence', [])}
    for kind in ('audio_decode', 'audio_alignment', 'human_listening'):
        require(kind in records, '音频缺少实际检查证据：' + kind)
        validate_record(episode, records[kind], expected)
        require(records[kind]['scope'] == 'FULL', '音频验收须覆盖完整任务')
