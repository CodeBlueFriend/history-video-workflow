"""Lossless MiniMax derivatives. No synthesis, web verification or canonical edits."""
import re
import shutil
from .core import digest, now, read, require, write

SOURCE = 'https://platform.minimax.cn/docs/api-reference/speech-t2a-http'
TAGS = ('laughs', 'chuckle', 'coughs', 'clear-throat', 'groans', 'breath', 'pant',
        'inhale', 'exhale', 'gasps', 'sniffs', 'sighs', 'snorts', 'burps',
        'lip-smacking', 'humming', 'hissing', 'emm', 'sneezes')
MODELS = tuple(f'speech-{v}-{q}' for v in ('2.8', '2.6', '02', '01') for q in ('hd', 'turbo'))
DEFAULT = {'schema': 1, 'enabled': True, 'model': 'speech-2.8-hd',
           'model_basis': 'RECOMMENDED_NOT_USER_CONFIRMED', 'emotion': 'auto',
           'internal_pause_seconds': 0.35, 'paragraph_min_characters': 80,
           'delivery': 'MINIMAX_WEB_MANUAL', 'web_support': 'NOT_VERIFIED',
           'pacing_version': 3}


def config(root):
    path = root / '00_项目配置/MiniMax配音稿配置.json'
    return {**DEFAULT, **(read(path) if path.exists() else {})}


def episode_config(episode):
    """A historical package supplies its config when no episode snapshot exists."""
    snapshot = episode.s.get('minimax_config_snapshot')
    if snapshot:
        return snapshot
    prior = episode.s.get('minimax_package')
    if prior:
        path = episode.path / prior['folder'] / '配音映射.json'
        if path.exists():
            return read(path)['config']
    return config(episode.root)


def validate_emotion(model, emotion):
    require(emotion in ('auto', 'happy', 'sad', 'angry', 'fearful', 'disgusted', 'surprised', 'calm', 'fluent', 'whisper'), '未知情绪')
    if emotion in ('fluent', 'whisper'):
        require(model.startswith('speech-2.6-'), 'fluent/whisper 保守限于2.6；2.8 fluent官方描述存在差异，未放行')


def spoken_text(rows):
    """Boundary tags live between audible paragraphs, never in standalone clips."""
    return '\n\n'.join((f'<#{row["pause_before_seconds"]:g}#>' if i and row.get('pause_before_seconds') else '')+row['spoken'] for i,row in enumerate(rows))


def pause_seconds(rows):
    return sum(float(x['tag'][2:-2]) for row in rows for x in row['insertions'] if x['tag'].startswith('<#')) + sum(row.get('pause_before_seconds',0) for row in rows[1:])


def valid_pause(value):
    import math
    require(type(value) in (int,float) and math.isfinite(value) and 0.01<=value<=99.99 and round(value,2)==value, '停顿须为0.01—99.99秒，最多两位小数')
    return value


def transform(script, cfg, plan):
    model = plan.get("model", cfg["model"])
    pause = cfg["internal_pause_seconds"]
    overrides = plan.get("paragraphs", {})
    rows = []
    pacing=cfg.get('pacing_version',1)
    require(pacing in (1,2,3), '未知停顿配置版本')
    sections=set(script.get('section_start_paragraphs',[]))
    require(sections<=set(p['id'] for p in script['paragraphs']), '转场停顿引用未知段落')
    if pacing==2:
        valid_pause(cfg['paragraph_pause_seconds']);valid_pause(cfg['section_pause_seconds'])
    for p in script['paragraphs']:
        text = p['text']
        for old, new in sorted(cfg.get('readings', {}).items(), key=lambda x: -len(x[0])):
            text = text.replace(old, new)
        require(not re.search(r'<#|\((?:' + '|'.join(TAGS) + r')\)', text), '原稿含控制标记，先核对纯口播稿')
        if pacing == 3:
            require(not re.search(r'\[(?:口语化|自然讲述)\]', text), '朗读说明不能写进配音正文')
        opt = overrides.get(p['id'], {})
        require(set(opt) <= {'emotion', 'direction', 'insertions', 'pause_before_seconds'}, '段落计划包含未知字段')
        require('pause_before_seconds' not in opt or pacing==2, '段间停顿覆盖仅支持旧版v2；v3仅接受经试听确认的段内标记')
        emotion = opt.get('emotion', cfg['emotion'])
        validate_emotion(model, emotion)
        insertions = opt.get('insertions')
        if insertions is None and pacing==3:
            insertions = []
        elif insertions is None:
            match = re.search(r'[。！？][”’」』]*', text)
            insertions = [{'offset': match.end(), 'tag': f'<#{pause:g}#>'}] if len(text) >= cfg['paragraph_min_characters'] and match and match.end() < len(text) else []
        positions = set()
        for item in insertions:
            offset, tag = item.get('offset'), item.get('tag')
            require(type(offset) is int and 0 < offset < len(text) and offset not in positions, '标记只能插在段落内部，不可同位堆叠')
            positions.add(offset)
            if pacing == 3:
                require(item.get('purpose') and item.get('reason') and item.get('listening_evidence'), '每个标记需记录语义目的、采用理由与实际试听证据')
                require(item.get('context') in ('normal', 'suffering'), '标记须记录是否涉及伤亡、刑讯或受害者遭遇')
                require(not (item['context'] == 'suffering' and tag in ('(laughs)', '(chuckle)')), '伤亡、刑讯及受害者遭遇不使用轻笑')
                support = plan.get('support', {})
                require(support.get('model') == model and support.get('model_verified') is True and support.get('web_verified') is True and support.get('evidence'), '控制标签须核实当前模型及网页入口支持')
                require(text[offset-1] in '。！？；，：、”’」』', '控制标记须在自然语义边界，不能拆分姓名、官称或词组')
                require(not any(abs(offset - prior) <= 1 for prior in positions if prior != offset), '禁止连续堆叠标签')
                for prior in positions:
                    if prior != offset:
                        between = text[min(prior, offset):max(prior, offset)]
                        require(bool(re.search(r'[\w\u4e00-\u9fff]', between)), '相邻控制标签之间须有可朗读文字')
            match = re.fullmatch(r'<#(\d+(?:\.\d{1,2})?)#>', tag or '')
            if match:
                require(0.01 <= float(match[1]) <= 99.99, '停顿超出范围')
            else:
                require(tag in {f'({t})' for t in TAGS} and model.startswith('speech-2.8-'), '语气标签需为官方白名单，且使用2.8模型')
        spoken = text
        for item in sorted(insertions, key=lambda i: i['offset'], reverse=True):
            spoken = spoken[:item['offset']] + item['tag'] + spoken[item['offset']:]
        # Reverse only recorded insertions, preserving every source character.
        restored = spoken
        shift = 0
        for item in sorted(insertions, key=lambda i: i['offset']):
            pos = item['offset'] + shift
            require(spoken[pos:pos + len(item['tag'])] == item['tag'], '控制标记位置不符')
            shift += len(item['tag'])
        for item in sorted(insertions, key=lambda i: i['offset'], reverse=True):
            preceding = sum(len(x['tag']) for x in insertions if x['offset'] < item['offset'])
            pos = item['offset'] + preceding
            restored = restored[:pos] + restored[pos + len(item['tag']):]
        require(restored == text, 'MiniMax稿与原稿不一致')
        rows.append({'id': p['id'], 'original': p['text'], **({'reading_text': text} if cfg.get('readings') else {}), 'spoken': spoken, 'emotion': emotion,
                     'direction': opt.get('direction', '说书人口吻，交代清楚人物关系；情绪随文本自然变化。'),
                     'insertions': insertions})
        if pacing==2:
            boundary=opt.get('pause_before_seconds',cfg['section_pause_seconds'] if p['id'] in sections else cfg['paragraph_pause_seconds'])
            valid_pause(boundary)
            rows[-1]['pause_before_seconds']=boundary if len(rows)>1 else 0
    return rows


def package(episode, plan=None, regenerate=False):
    script = episode.s.get('script')
    require(script and script.get('paragraphs'), '请先导入口播稿')
    locked = bool(episode.s.get('lock'))
    if locked:
        episode.require_locked()
    cfg = episode_config(episode)
    if episode.s.get('timing_contract_version') and episode.s.get('timing_calibration'):
        cfg = episode.s['timing_calibration']['minimax_config']
        require(not plan, '新版已校准合同不接受临时配音标记覆盖；先重校准')
    plan = plan or {}
    if cfg.get('pacing_version') == 3:
        saved_plan = episode.s.get('minimax_control_plan') or {}
        require(not plan or plan == saved_plan, 'v3标记计划须先用 minimax-plan 绑定并重新核验时长')
        plan = saved_plan
    require(set(plan) <= {'script_hash', 'model', 'paragraphs', 'support'}, 'MiniMax计划包含未知字段')
    if plan:
        require(plan.get('script_hash') == digest(script['text']), 'MiniMax计划对应旧稿，请重建')
    model = plan.get('model', cfg['model'])
    require(model in MODELS, '未知MiniMax模型')
    validate_emotion(model, cfg['emotion'])
    pause = cfg['internal_pause_seconds']
    require(isinstance(pause, (int, float)) and not isinstance(pause, bool) and 0.01 <= pause <= 99.99 and round(pause, 2) == pause, '停顿需为0.01—99.99秒，最多两位小数')
    require(isinstance(cfg['paragraph_min_characters'], int) and cfg['paragraph_min_characters'] > 0, '段落阈值须为正整数')
    overrides = plan.get('paragraphs', {})
    require(isinstance(overrides, dict) and set(overrides) <= {p['id'] for p in script['paragraphs']}, '段落编号无效')
    rows = transform(script, cfg, plan)
    payload = {'source_hash': digest(script['text']), 'config': cfg, 'model': model, 'paragraphs': rows}
    if cfg.get('pacing_version') == 3:
        payload['control_plan_hash'] = digest(plan)
    if cfg.get('pacing_version') == 2:
        payload['section_start_paragraphs'] = script.get('section_start_paragraphs',[])
    key = digest(payload)
    prior = episode.s.get('minimax_package')
    if prior and prior['package_hash'] == key and not regenerate:
        old = read(episode.path / prior['folder'] / '配音映射.json')
        if old['source_stage'] == ('LOCKED' if locked else 'DRAFT_NOT_LOCKED') and check(episode)['status'] == 'CURRENT':
            result = {'folder': str(episode.path / prior['folder']), 'reused': True, 'text_parity': 'PASS'}
            if locked and read(episode.root / '00_项目配置/工作台配置.json').get('output_dir'):
                result['formal_task'] = deliver_formal(episode)
            return result
    base = episode.path / '02_文稿/MiniMax版本'
    versions = sorted(base.glob('v[0-9]*'))
    version = max([int(p.name[1:]) for p in versions] or [0]) + 1
    folder = base / f'v{version:03d}'
    data = {**payload, 'package_hash': key, 'created_at': now(),
            'source_stage': 'LOCKED' if episode.s.get('lock') else 'DRAFT_NOT_LOCKED',
            'documentation': SOURCE, 'documentation_checked': '2026-10-29',
            'web_support': 'NOT_VERIFIED', 'listening_review': 'NOT_PERFORMED',
            'text_parity': 'PASS', 'explicit_pause_seconds': pause_seconds(rows),
            'section_start_paragraphs':script.get('section_start_paragraphs',[]),
            'boundary_pause_delivery':('v3默认无自动停顿；仅记录已确认标记。' if cfg.get('pacing_version') == 3 else '合并稿包含段间标记；逐段文件不带首尾标记，分段音频需按映射检查拼接间隔')}
    write(folder / '原口播稿.txt', script['text'])
    write(folder / 'MiniMax配音稿.txt', spoken_text(rows))
    write(folder / '配音映射.json', data)
    directions = ['# MiniMax 分段语气说明', '', '仅复制配音稿正文到配音框；本说明不朗读。',
                  '情绪auto表示由模型自行判断；API调用时省略emotion字段。其他情绪在设置中选择，不写入正文。',
                  '网页支持与试听未验证；模型为建议值。草稿不可作为正式锁稿配音任务。',
                  '试听任务：选择平静叙述、姓名年代密集和关键转折各一段；固定模型、音色和速度，对照纯文本与少量候选，实际听审后再决定是否采用。',
                  '默认自然讲述，不强制添加停顿或语气标签；候选须结合语义、模型和实际网页支持与试听结果确认。', '']
    for r in rows:
        write(folder / f'分段/{r["id"]}.txt', r['spoken'])
        directions.append(f'- {r["id"]}：{r["emotion"]}；{r["direction"]}')
        if r.get('pause_before_seconds'): directions.append(f'  段前停顿 {r["pause_before_seconds"]:g} 秒；已在合并稿标记，单段文件不含该间隔。')
        for item in r['insertions']:
            if cfg.get('pacing_version') == 3:
                directions.append(f'  位置 {item["offset"]}：{item["tag"]}；目的：{item["purpose"]}；采用原因：{item["reason"]}；试听依据：{item["listening_evidence"]}')
    write(folder / '语气说明.md', '\n'.join(directions) + '\n')
    episode.s['minimax_package'] = {'folder': str(folder.relative_to(episode.path)), 'source_hash': data['source_hash'], 'package_hash': key}
    episode.save('生成独立MiniMax配音稿，保留原稿和旧版本')
    output = read(episode.root / '00_项目配置/工作台配置.json').get('output_dir')
    result = {'folder': str(folder), 'version': version, 'paragraphs': len(rows), 'explicit_pause_seconds': data['explicit_pause_seconds'], 'text_parity': 'PASS', 'web_support': 'NOT_VERIFIED'}
    if output and locked:
        result['formal_task'] = deliver_formal(episode)
    return result


def set_plan(episode, plan):
    """Bind an auditioned v3 plan and invalidate all audio-dependent state."""
    script = episode.s.get('script')
    require(script and plan.get('script_hash') == digest(script['text']), '计划必须绑定当前正文哈希')
    cfg = episode_config(episode)
    require(cfg.get('pacing_version') == 3, '旧版快照须显式升级后再采用新计划')
    require(set(plan) <= {'script_hash', 'model', 'paragraphs', 'support'}, 'MiniMax计划包含未知字段')
    require(set(plan.get('paragraphs', {})) <= {p['id'] for p in script['paragraphs']}, '段落编号无效')
    transform(script, cfg, plan)
    old = episode.s.get('minimax_control_plan') or {}
    if old == plan:
        return {'status': 'UNCHANGED', 'plan_hash': digest(plan)}
    episode.s.setdefault('minimax_control_plan_history', []).append(old)
    episode.s['minimax_control_plan'] = plan
    episode.invalidate('audio')
    episode.s['user_audio_acceptance'] = None
    episode.s['direct_full_audio_measurement'] = None
    for asset in episode.s.get('assets', {}).values():
        if asset.get('kind') == 'audio': asset['stale'] = True
    episode.s['audio_tasks'] = []
    episode.s['formal_audio_task'] = None
    episode.s['timing_calibration'] = None
    episode.s['estimate'] = None
    episode.save('更新MiniMax语义标签计划；音频、试听与时长须重新核验')
    return {'status': 'UPDATED', 'plan_hash': digest(plan), 'audio_invalidated': True}


def upgrade_pacing(episode, data):
    """Explicitly adopt the current v3 defaults without modifying the script."""
    require(data.get('authorized_by') == 'USER' and data.get('authorization_text') and data.get('reason'), '升级需要用户明确指令及记录理由')
    cfg = config(episode.root)
    require(cfg.get('pacing_version') == 3, '当前项目默认配置不是v3')
    old = episode_config(episode)
    if old == cfg:
        return {'status': 'UNCHANGED', 'config_hash': digest(cfg)}
    episode.s.setdefault('minimax_upgrade_history', []).append({
        'at': now(), 'authorization_text': data['authorization_text'], 'reason': data['reason'],
        'old_config': old, 'new_config': cfg, 'previous_lock': episode.s.get('lock'),
        'previous_package': episode.s.get('minimax_package')})
    episode.s['minimax_config_snapshot'] = cfg
    episode.s['minimax_control_plan'] = {}
    episode.invalidate('audio')
    episode.s['user_audio_acceptance'] = None
    episode.s['direct_full_audio_measurement'] = None
    for asset in episode.s.get('assets', {}).values():
        if asset.get('kind') == 'audio': asset['stale'] = True
    episode.s['lock'] = None
    episode.s['timing_calibration'] = None
    episode.s['estimate'] = None
    episode.s['audio_tasks'] = []
    episode.s['formal_audio_task'] = None
    episode.save('显式升级MiniMax v3；保留旧锁稿记录，重新核验时长与音频')
    return {'status': 'UPGRADED', 'config_hash': digest(cfg), 'lock': 'REQUIRES_REVALIDATION', 'audio_invalidated': True}


def check(episode):
    entry = episode.s.get('minimax_package')
    if not entry:
        return {'status': 'MISSING'}
    data = read(episode.path / entry['folder'] / '配音映射.json')
    folder = episode.path / entry['folder']
    intact = (folder / '原口播稿.txt').read_text(encoding='utf-8') == episode.s['script']['text']
    intact = intact and (folder / 'MiniMax配音稿.txt').read_text(encoding='utf-8') == spoken_text(data['paragraphs'])
    intact = intact and all((folder / f'分段/{r["id"]}.txt').read_text(encoding='utf-8') == r['spoken'] for r in data['paragraphs'])
    payload = {k: data[k] for k in ('source_hash', 'config', 'model', 'paragraphs')}
    if data['config'].get('pacing_version') == 3:
        payload['control_plan_hash'] = data.get('control_plan_hash')
    if data['config'].get('pacing_version') == 2:
        payload['section_start_paragraphs'] = data.get('section_start_paragraphs',[])
    intact = intact and digest(payload) == entry['package_hash'] == data['package_hash']
    pacing_stale = False
    if data['config'].get('pacing_version') in (2,3):
        cfg = episode_config(episode)
        if episode.s.get('timing_contract_version') and episode.s.get('timing_calibration'):
            cfg = episode.s['timing_calibration']['minimax_config']
        pacing_stale = cfg != data['config'] or episode.s['script'].get('section_start_paragraphs',[]) != data.get('section_start_paragraphs',[])
        if data['config'].get('pacing_version') == 3:
            pacing_stale = pacing_stale or data.get('control_plan_hash') != digest(episode.s.get('minimax_control_plan') or {})
    status = 'STALE' if pacing_stale or data['source_hash'] != digest(episode.s['script']['text']) else ('CURRENT' if intact else 'MODIFIED')
    return {'status': status,
            'folder': entry['folder'], 'web_support': data['web_support'], 'listening_review': data['listening_review']}


def deliver_formal(episode):
    from .layout import ensure_episode_layout
    from .core import inside, file_hash
    from .intake import formal_task
    from pathlib import Path
    episode.require_locked()
    require(check(episode)['status'] == 'CURRENT', 'MiniMax稿不完整或已过期')
    base = Path(ensure_episode_layout(episode)['directory'])
    source = episode.path / episode.s['minimax_package']['folder']
    dest = inside(base, '01_故事文稿/MiniMax配音稿/' + source.name)
    for path in source.rglob('*'):
        if path.is_file():
            target = inside(dest, path.relative_to(source))
            if target.exists():
                require(file_hash(target) == file_hash(path), '桌面配音稿已修改，不覆盖：' + str(target))
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
    canonical = base / f'01_故事文稿/口播定稿/口播定稿_{episode.s["lock"]["script_hash"][:16]}.txt'
    if canonical.exists():
        require(canonical.read_text() == episode.s['script']['text'], '桌面纯正文已修改，不覆盖')
    else:
        write(canonical, episode.s['script']['text'])
    return formal_task(episode)
