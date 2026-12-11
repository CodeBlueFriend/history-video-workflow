"""Optional single-scene player handoff; never writes a Jianying native project."""
import copy
import html
import json
import shutil
import subprocess
import array
import math
import sys
from pathlib import Path
from .core import digest, file_hash, inside, now, read, require, write

MODE = 'DOUBAO_JIANYING_PLAYER'
DEFAULTS = {
    'schema': 1, 'mode': MODE, 'account_name': '长灯说史',
    'canvas': {'width': 1920, 'height': 1080, 'fps': 30},
    'palette': {'night': '#111F38', 'deep': '#0A1325', 'sand': '#D7B87C', 'ivory': '#F4EDD9', 'muted': '#8E9CAF'},
    'layout': {'cover': [112, 160, 780, 585], 'text': [1012, 230, 780, 420],
               'waveform': [1012, 690, 760, 64], 'progress': [112, 814, 1660, 4],
               'captions': [160, 900, 1600, 130]},
    'motion': {'kind': 'audio_waveform', 'source': 'actual_audio_envelope', 'bars': 48,
               'max_height_px': 64, 'full_scene_zoom': False, 'disc_rotation': False},
    'captions': {'font_family': 'Noto Sans SC', 'weight': 600, 'font_size_px': 108, 'top_px': 900},
    'audio_speed': 1.0, 'body_images': 0, 'covers': 5,
    'editor_status': 'HANDOFF_ONLY_NOT_TESTED', 'native_project': False,
    'policy': '用户选用的独立版本；单场景全程展示，不套用多图密度或120秒切图规则。音频/封面/最终视听验收要求仍保留。'
}


def config(root):
    path = root / '00_项目配置/播放器版配置.json'
    data = read(path) if path.exists() else copy.deepcopy(DEFAULTS)
    require(data.get('mode') == MODE, '播放器模式未知')
    require(data.get('audio_speed') == 1.0, '播放器交接保留原速')
    require(data.get('canvas') == DEFAULTS['canvas'], '当前模板仅支持1920×1080/30fps')
    for key in ('layout', 'motion', 'captions'):
        require(data.get(key) == DEFAULTS[key], '当前模板尚不支持自定义 ' + key)
    return data


def select(episode, reason):
    require(isinstance(reason, str) and reason.strip(), '须记录用户选择播放器版本的依据')
    selected = {'profile': config(episode.root), 'authorization': reason.strip()}
    old = episode.s.get('player_variant')
    if old and old.get('profile') == selected['profile'] and old.get('authorization') == selected['authorization']:
        return {'reused': True, **old}
    if old:
        episode.s.setdefault('player_variant_history', []).append(copy.deepcopy(old))
    selected['selected_at'] = now()
    episode.s['player_variant'] = selected
    episode.s['active_visual_mode'] = MODE
    if episode.s.get('timing_contract_version'):
        from .timing import set_policy, policy
        set_policy(episode, {'policy': {**policy(episode.s), 'playback_rate': 1.0}, 'reason': reason})
    episode.save('新增豆包＋Jianying Editor播放器版本；保留原多图配置')
    return selected


def order(state):
    if state.get('active_visual_mode') == MODE:
        return ('audio-anchors', 'covers', 'player-assets', 'external-edit')
    return ('audio-anchors', 'body-images', 'covers', 'timed-plan', 'external-edit')


def package(episode, font_file):
    from .workflow import require_audio, require_covers
    from .publishing import video_title
    require(episode.s.get('active_visual_mode') == MODE, '先选择播放器版本')
    accepted = require_audio(episode)
    require_covers(episode)
    from .jobs import inputs
    current = inputs(episode, 'player-assets')
    require(any(j['task_type'] == 'player-assets' and j['state'] == 'RUNNING' and j['input_hashes'] == current for j in episode.s.get('external_jobs', [])), '先用job-start领取当前player-assets任务')
    p = episode.s['player_variant']['profile']
    font_file = Path(font_file).resolve()
    require(font_file.is_file(), '缺少已核验Noto Sans SC 600字体文件')
    from fontTools.ttLib import TTFont
    font = TTFont(font_file)
    names = [n.toUnicode() for n in font['name'].names if n.nameID in (1, 16)]
    require(any(n == 'Noto Sans SC' for n in names) and font['OS/2'].usWeightClass == 600, '字体实际family/weight须为Noto Sans SC/600')
    font.close()
    covers = [a for a in episode.s['assets'].values() if a['kind'] == 'cover' and a.get('cover_target') == 'LANDSCAPE_4_3' and a.get('review') and not a.get('stale')]
    require(covers, '缺少4:3已核验封面')
    cover = covers[-1]
    audio = [episode.s['assets'][t['id']] for t in episode.s['audio_tasks']]
    require(len(audio) == 1, '当前低算力模板需要一条完整旁白；不自动拼接')
    title = video_title(episode.s)
    binding = {'audio_acceptance': accepted['input_hash'], 'cover': cover['sha256'], 'title': title,
               'profile': p, 'font': file_hash(font_file),
               'template': file_hash(Path(__file__).parent/'templates/player.html')}
    key = digest(binding)
    previous = episode.s.get('player_packages', [])
    if previous and previous[-1]['input_hash'] == key:
        for f in previous[-1]['files']: episode.verify_file(f)
        return {**previous[-1], 'reused': True}
    folder = episode.path / f'09_播放器版/v{len(previous)+1:03d}'
    folder.mkdir(parents=True, exist_ok=False)
    shutil.copy2(inside(episode.path, cover['path']), folder/'封面.png')
    suffix = Path(audio[0]['path']).suffix
    audio_name = '完整旁白' + suffix
    shutil.copy2(inside(episode.path, audio[0]['path']), folder/audio_name)
    shutil.copy2(font_file, folder/'NotoSansSC600.ttf')
    write(folder/'口播全文.txt', episode.s['script']['text'])
    envelope = audio_envelope(folder/audio_name)
    write(folder/'音频波形.json', envelope)
    write(folder/'waveform.js', 'window.waveformData=' + json.dumps(envelope) + ';')
    template = (Path(__file__).parent/'templates/player.html').read_text()
    for name, color in DEFAULTS['palette'].items():
        template = template.replace(color.lower(), p['palette'][name]).replace(color.upper(), p['palette'][name])
    rendered = template.replace('__TITLE_HTML__', html.escape(title).replace('，', '，<br>', 1)).replace('__TITLE__', html.escape(title)).replace('__ACCOUNT__', html.escape(p['account_name'])).replace('__AUDIO__', html.escape(audio_name)).replace('__SECONDS__', str(audio[0]['seconds']))
    write(folder/'播放器预览.html', rendered)
    spec = {'schema': 1, 'input_hash': key, 'status': 'HANDOFF_NOT_RENDERED', 'title': title,
            'profile': p, 'duration_seconds': audio[0]['seconds'], 'audio_acceptance': accepted,
            'layers': [{'id':'background','file':'播放器底板.png','start':0,'end':audio[0]['seconds']},
                       {'id':'audio','file':audio_name,'start':0,'speed':1},
                       {'id':'waveform','bounds':p['layout']['waveform'],'data':'音频波形.json','implementation':'外部编辑器能力待验证，禁止用随机波动冒充音频响应'},
                       {'id':'subtitles','bounds':p['layout']['captions'],'source':'口播全文.txt','timing':'由完整音频识别并逐卡校对，未预造SRT'}],
            'limitations':['HTML为本地交互预览，不是Jianying原生草稿','PNG底板和波形数据须实际生成后加入交接包','未执行剪辑、视频导出、软件能力验收']}
    write(folder/'剪辑交接.json',spec)
    instruction = f'''请使用 Jianying Editor 制作《{title}》的播放器版本。
账号：{p['account_name']}。本任务仅在我明确让你开始剪辑后执行。
素材以同目录文件为准，不改口播、不生成新历史图片、不重做封面。
画布1920×1080，30fps；完整旁白原速1.0，保持{audio[0]['seconds']:.6f}秒，不拉伸音频、不加循环旁白、不用空白凑30分钟。
播放器底板全程固定显示；按剪辑交接.json保留封面、账号和标题的位置。
在右侧指定区域使用真实音频驱动的波形。音频波形.json是包络数据，不是剪映插件；先检查你当前工具是否支持音频响应或可导入动画，不支持就说明缺口，不能声称已经响应。
进度条按实际音频时间线性前进。不要整图缩放、来回平移、把封面文字旋转。若工具不支持波形，可提出低成本旋转唱片备选，但须另画无文字圆盘，不能冒称已实现。
从音频识别字幕，与口播全文.txt逐条校对。思源黑体 Noto Sans SC，600，108px，字幕顶边900px，单行不超安全宽度1600px；需要拆句时同步SRT和实际字幕卡。
不加背景音乐。保留清晰语音，切勿自动变速、改写、添加解说或来源小字。
输出前核验完整音轨、首尾边界、字幕逐卡、实际字体和波形运动。保存可恢复工程，导出后再完整通看与听审。未做的检查保持待完成。
目前这个包仅为交接素材，未验证你所使用的Jianying Editor版本。先列出已导入文件和能力缺口，不要把HTML当作剪映工程。
'''
    write(folder/'给豆包的剪辑指令.txt', instruction)
    files = [{'path':str(f.relative_to(episode.path)), 'sha256':file_hash(f)} for f in sorted(folder.iterdir()) if f.is_file()]
    record = {'input_hash':key, 'folder':str(folder.relative_to(episode.path)), 'files':files, 'status':'HANDOFF_NOT_RENDERED', 'created_at':now()}
    episode.s.setdefault('player_packages', []).append(record)
    episode.save('生成播放器交接源文件；未剪辑或导出视频')
    return record


def audio_envelope(path):
    """Read actual PCM at 20 Hz; no random animation and no video encoding."""
    result = subprocess.run(['ffmpeg','-nostdin','-v','error','-i',str(path),'-map','0:a:0','-ac','1','-ar','8000','-f','s16le','-'], capture_output=True)
    require(result.returncode == 0, '波形完整解码失败')
    samples = array.array('h', result.stdout)
    if sys.byteorder != 'little': samples.byteswap()
    step = 400
    rms = [math.sqrt(sum(v*v for v in samples[i:i+step])/len(samples[i:i+step])) for i in range(0,len(samples),step)]
    peak = max(rms, default=0)
    values = [round((v/peak)**.65,4) if peak else 0 for v in rms]
    return {'method':'actual mono PCM RMS, 8000 Hz, 400-sample windows','samples_per_second':20,'source_sha256':file_hash(path),'values':values,'silent_audio':peak==0}
