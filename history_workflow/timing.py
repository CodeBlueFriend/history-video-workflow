"""Explicit synthesis and projection contracts; V6 states retain their old path."""
import copy
import math
from pathlib import Path
from .core import digest, effective, file_hash, require, now, duration, read

SETTINGS=('model','voice','speed','emotion','pause_policy','segmentation')


def enabled(state): return state.get('timing_contract_version') == 1


def policy(state):
    player=state.get('active_visual_mode')=='DOUBAO_JIANYING_PLAYER'
    default=1.0 if player else state.get('editing_defaults',{}).get('audio',{}).get('default_playback_rate',1.0)
    return state.get('timing_policy') or {'playback_rate':default,'trim_seconds':0,'net_visual_seconds':0}


def number(x,positive=False):
    require(type(x) in (int,float) and math.isfinite(x) and (x>0 if positive else x>=0),'时长数值无效')
    return x


def project(seconds,p):
    rate=number(p['playback_rate'],True);trim=number(p.get('trim_seconds',0));extra=number(p.get('net_visual_seconds',0))
    require(trim<=seconds,'裁切超过音轨长度')
    return (seconds-trim)/rate+extra


def projection_hash(s):
    return digest({'target':s['range'],'mode':s.get('active_visual_mode','MULTI_IMAGE'),'policy':policy(s)})


def preview(s,config):
    from .minimax import transform, spoken_text, pause_seconds
    rows=transform(s['script'],config, s.get('minimax_control_plan') or {})
    spoken=spoken_text(rows) if config.get('pacing_version',1) in (2,3) else [r['spoken'] for r in rows]
    pause=pause_seconds(rows)
    return {'spoken_hash':digest(spoken),'pause_seconds':pause,'config_hash':digest(config)}


def register_full_audio_measurement(episode, path):
    """Use a decoded full recording for duration only; content/listening stay pending."""
    from .intake import decode
    from .layout import episode_directory
    from .minimax import check
    inbox = episode_directory(episode) / '02_音频素材/待导入'
    path = Path(path).resolve()
    require(path.is_file() and path.parent == inbox.resolve(), '只能测量本集待导入目录中的完整音频')
    require(check(episode)['status'] == 'CURRENT', '当前 MiniMax 稿须先生成并核对')
    direct = episode.s.get('direct_audio_policy') or {}
    require(direct.get('status') == 'USER_AUTHORIZED_DIRECT_FULL_AUDIO'
            and direct.get('script_hash') == digest(episode.s['script']['text']), '缺少当前稿直生成授权')
    before = (path.stat().st_size, path.stat().st_mtime_ns)
    sha = file_hash(path)
    measured = decode(path)
    require(before == (path.stat().st_size, path.stat().st_mtime_ns) and file_hash(path) == sha,
            '测量期间音频文件变化')
    receipt = {'status': 'DECODED_DURATION_ONLY', 'path': str(path), 'audio_sha256': sha,
               'duration_seconds': measured['seconds'], 'script_hash': digest(episode.s['script']['text']),
               'minimax_package_hash': episode.s['minimax_package']['package_hash'],
               'decode': measured, 'content_review': 'PENDING', 'human_listening': 'PENDING', 'measured_at': now()}
    previous = episode.s.get('direct_full_audio_measurement') or {}
    if all(previous.get(key) == receipt[key] for key in ('status', 'path', 'audio_sha256',
           'duration_seconds', 'script_hash', 'minimax_package_hash')):
        return {**previous, 'reused': True}
    episode.s['direct_full_audio_measurement'] = receipt
    episode.s['estimate'] = None
    episode.save('登记完整音轨的解码实测时长；不代表口播一致或听审通过')
    return receipt


def estimate_state(s):
    require(s.get('script') and s['script'].get('text'), '尚无口播正文')
    c=s.get('timing_calibration')
    if not c:
        direct=s.get('direct_audio_policy') or {}
        if direct:
            require(direct.get('status')=='USER_AUTHORIZED_DIRECT_FULL_AUDIO'
                    and direct.get('episode')==s.get('episode')
                    and direct.get('script_hash')==digest(s['script']['text'])
                    and direct.get('authorization_text'), '全篇直生成授权缺失或对应旧稿')
            measured = s.get('direct_full_audio_measurement') or {}
            if measured:
                require(measured.get('status') == 'DECODED_DURATION_ONLY'
                        and measured.get('script_hash') == digest(s['script']['text'])
                        and measured.get('minimax_package_hash') == (s.get('minimax_package') or {}).get('package_hash'),
                        '完整音轨时长回执对应旧稿或旧配音包')
                audio_path = Path(measured['path'])
                require(audio_path.is_file() and file_hash(audio_path) == measured['audio_sha256']
                        and abs(duration(audio_path) - measured['duration_seconds']) < 0.01,
                        '完整音轨时长回执文件已变化')
                audio = number(measured['duration_seconds'], True)
                video = project(audio, policy(s)); ph = projection_hash(s)
                cfg = s.get('minimax_config_snapshot') or {}
                return {'characters': effective(s['script']['text'], direct.get('readings',{})),
                        'count_version': 1, 'rate': None,
                        'basis': 'MEASURED_FULL_AUDIO_PENDING_CONTENT_REVIEW',
                        'audio_seconds': audio, 'video_seconds': video,
                        'prediction_interval': [video, video],
                        'synthesis_hash': digest({'script_hash': measured['script_hash'],
                                                  'minimax_package_hash': measured['minimax_package_hash'],
                                                  'config': cfg, 'audio_sha256': measured['audio_sha256']}),
                        'projection_hash': ph,
                        'timing_plan_hash': digest([measured['audio_sha256'], measured['minimax_package_hash'], ph, video]),
                        'timing_profile_hash': None,
                        'config': {'settings': 'UNCONFIRMED_UNTIL_CONTENT_REVIEW', 'voice': None},
                        'measured_audio_sha256': measured['audio_sha256'],
                        'in_range': s['range'][0] <= video <= s['range'][1],
                        'calibration_note': '完整音轨已全程解码，时长实测；正文对应、实际网页设置和人工听审仍待核验'}
            low,high=direct.get('rate_range',[0,0])
            require(type(low) in (int,float) and type(high) in (int,float) and 0<low<=high,
                    '全篇直生成估算语速区间无效')
            from .minimax import transform, pause_seconds
            cfg=s.get('minimax_config_snapshot') or {}
            rows=transform(s['script'],cfg,s.get('minimax_control_plan') or {})
            pauses=pause_seconds(rows)
            units=effective(s['script']['text'],direct.get('readings',{}))
            audio_low=60*units/high+pauses
            audio_high=60*units/low+pauses
            p=policy(s);video_low=project(audio_low,p);video_high=project(audio_high,p)
            midpoint=(video_low+video_high)/2;ph=projection_hash(s)
            plan_hash=digest({'script_hash':digest(s['script']['text']),'direct_audio_policy':direct,
                              'pause_seconds':pauses,'projection_hash':ph,
                              'interval':[video_low,video_high]})
            return {'characters':units,'count_version':1,'rate':None,'basis':'DIRECT_FULL_AUDIO_TEXT_ESTIMATE',
                    'audio_seconds':(audio_low+audio_high)/2,'video_seconds':midpoint,
                    'prediction_interval':[video_low,video_high],
                    'synthesis_hash':digest({'script_hash':digest(s['script']['text']),'config':cfg, **({'control_plan':s.get('minimax_control_plan') or {}} if cfg.get('pacing_version') == 3 else {})}),
                    'projection_hash':ph,'timing_plan_hash':plan_hash,'timing_profile_hash':None,
                    'config':{'settings':'UNCONFIRMED_UNTIL_FULL_GENERATION','voice':'UNCONFIRMED_UNTIL_FULL_GENERATION'},
                    'in_range':s['range'][0]<=video_low and video_high<=s['range'][1],
                    'calibration_note':'按用户授权直接生成全篇音频；字数与插入停顿预测区间，非样音实测；全篇生成后须以实际音轨复核'}
        # A user-accepted complete recording is the authoritative duration.
        # It does not establish provider, voice, or speed settings.
        accepted=s.get('user_audio_acceptance') or {}
        require(accepted.get('status')=='USER_ACCEPTED_AS_AUDIO_ACCEPTANCE', 'WAITING_SAMPLE: 需要真实样音与已确认配音设置')
        require(accepted.get('script_hash')==digest(s['script']['text']), '用户授权音频对应旧稿')
        require(accepted.get('human_listening')=='USER_CONFIRMED_COMPLETE', '完整音频尚未由用户确认听审')
        require(accepted.get('audio_sha256') and isinstance(accepted.get('duration_seconds'), (int,float)), '完整音频缺少哈希或实测时长')
        audio=number(accepted['duration_seconds'],True)
        video=project(audio,policy(s));ph=projection_hash(s)
        return {'characters':len(s['script']['text']),'count_version':1,'rate':None,
                'basis':'USER_ACCEPTED_FULL_AUDIO','audio_seconds':audio,'video_seconds':video,
                'prediction_interval':[video,video],'synthesis_hash':digest({'script_hash':accepted['script_hash'],'audio_sha256':accepted['audio_sha256']}),
                'projection_hash':ph,'timing_plan_hash':digest([accepted['audio_sha256'],ph,video]),
                'timing_profile_hash':None,'config':{'settings':None,'voice':None},
                'accepted_audio_sha256':accepted['audio_sha256'],'in_range':s['range'][0]<=video<=s['range'][1],
                'calibration_note':'按用户确认完整音轨实测时长；未推断模型、音色或语速'}
    require(c.get('hash') == digest({k:v for k,v in c.items() if k!='hash'}), '校准档案已被修改，重新校准')
    snapshot=s.get('minimax_config_snapshot')
    if snapshot:
        require({**snapshot,'readings':c.get('readings',{})}==c['minimax_config'], '停顿或配音配置已变化，需要重新校准')
    n=effective(s['script']['text'],c.get('readings'))
    derivative=preview(s,c['minimax_config'])
    settings=c['settings'];require(all(settings.get(k) is not None for k in SETTINGS),'样音设置不完整')
    # Natural pauses are already in the measured rate. Explicit inserted pauses
    # are removed from sample denominators and added to the full text once.
    extra=derivative['pause_seconds']
    audio=60*n/c['rate']+extra
    limits=[project(60*n/c['rate_range'][1]+extra,policy(s)),project(60*n/c['rate_range'][0]+extra,policy(s))]
    synth=digest({'text':digest(s['script']['text']),'derivative':derivative,'calibration':c['hash'],'readings':c.get('readings',{}),'settings':settings})
    ph=projection_hash(s)
    return {'characters':n,'count_version':1,'rate':c['rate'],'basis':'MEASURED_SAMPLE','audio_seconds':audio,'video_seconds':project(audio,policy(s)), 'prediction_interval':limits,
            'synthesis_hash':synth,'projection_hash':ph,'timing_plan_hash':digest([synth,ph,limits]),'timing_profile_hash':c['hash'], 'config':{'readings':c.get('readings',{}),'settings':settings,'voice':settings['voice']},
            'in_range':s['range'][0]<=limits[0]<=limits[1]<=s['range'][1]}


def calibrate(episode,data):
    require(enabled(episode.s),'旧集需显式迁移后才能使用新版时长合同')
    from .minimax import config
    settings=data.get('settings',{});require(all(settings.get(k) is not None for k in SETTINGS),'必须确认模型、音色、速度、情绪、停顿和分段')
    require(data.get('settings_confirmed') is True and data.get('evidence'),'缺少真实网页设置确认依据')
    samples=data.get('samples',[]);require(len(samples)>=2,'至少两类代表段落样音')
    rates=[];units=seconds_sum=0;stored=[]
    from .intake import decode
    for sample in samples:
        measured=decode(sample['file'])['seconds'];n=effective(sample['text'],data.get('readings'))
        pauses=number(sample.get('explicit_pause_seconds',0));require(n>0 and measured>pauses,'样音有效文字或长度不足')
        evidence=sample.get('review');require(evidence and evidence.get('reviewer') and evidence.get('text_matches') is True and evidence.get('listened') is True and evidence.get('evidence'),'样音须实际核对文本与听感')
        item=episode.copy_asset(sample['file'],'校准');rates.append(60*n/(measured-pauses));units+=n;seconds_sum+=measured-pauses
        stored.append({**item,'text_hash':digest(sample['text']),'units':n,'seconds':measured,'explicit_pause_seconds':pauses,'review':evidence})
    require(120<=sum(x['seconds'] for x in stored)<=240,'代表样音合计须为2—4分钟')
    cfg=copy.deepcopy(episode.s.get('minimax_config_snapshot') or config(episode.root));cfg['readings']=data.get('readings',{});require(settings['model']==cfg['model'],'样音模型与MiniMax派生配置不一致')
    c={'samples':stored,'settings':settings,'readings':data.get('readings',{}),'rate':60*units/seconds_sum,'rate_range':[min(rates),max(rates)],'minimax_config':cfg,'evidence':data['evidence']}
    c['hash']=digest(c)
    if (episode.s.get('timing_calibration') or {}).get('hash')==c['hash']:return {**c,'reused':True}
    episode.s.setdefault('timing_calibration_history',[]).append(copy.deepcopy(c))
    episode.s['timing_calibration']=c
    episode.s['estimate']=None
    episode.s['audio_acceptance']=None;episode.s['formal_audio_task']=None
    for a in episode.s.get('assets',{}).values():
        if a.get('kind')=='audio':a['stale']=True
    episode.s['export']=episode.s['accepted']=None
    episode.save('采用真实样音校准；保留历史预测')
    return c


def measure_estimate(episode):
    result=estimate_state(episode.s); result['input_hash']=episode.signature()
    episode.s.setdefault('timing_estimates',[]).append({**result,'created_at':now()})
    episode.s['estimate']=result
    episode.s['export']=episode.s['accepted']=None
    episode.save('统一时长预测')
    return result


def validate_current(episode):
    result=estimate_state(episode.s)
    require(result['in_range'],'预测区间不能完整落入目标档；补校准/补稿或显式改档')
    require((episode.s.get('estimate') or {}).get('timing_plan_hash')==result['timing_plan_hash'],'时长合同已变化，重新 timing')
    if result.get('basis')=='USER_ACCEPTED_FULL_AUDIO':
        from .workflow import require_audio
        accepted=require_audio(episode)
        require(accepted['audio_sha256']==result['accepted_audio_sha256'],'用户验收的完整音频哈希不一致')
    elif result.get('basis') in ('DIRECT_FULL_AUDIO_TEXT_ESTIMATE', 'MEASURED_FULL_AUDIO_PENDING_CONTENT_REVIEW'):
        pass
    else:
        for sample in episode.s['timing_calibration']['samples']:episode.verify_file(sample)
    return result


def set_policy(episode,data):
    require(enabled(episode.s) and data.get('reason'),'策略修改须新版合同和原因')
    p=data['policy'];project(3600,p)
    target=data.get('target_video_seconds',episode.s['range'])
    require(len(target)==2 and 900<=target[0]<=target[1]<=3600,'正式目标须15—60分钟')
    episode.s.setdefault('timing_policy_history',[]).append({'policy':policy(episode.s),'target':episode.s['range'],'reason':data['reason'],'at':now()})
    episode.s['timing_policy']=p;episode.s['range']=target
    episode.s['audio_acceptance']=None;episode.s['plan']=None;episode.s['export']=episode.s['accepted']=episode.s['handoff']=None
    # Content lock and reviewed raw audio remain reusable; projection must pass again.
    if episode.s.get('script') and episode.s.get('timing_calibration'):measure_estimate(episode)
    else:episode.save('更新成片投影策略')
    return {'policy':p,'target':target,'raw_audio_preserved':True}


def validate_audio(episode,total):
    e=validate_current(episode);p=project(total,policy(episode.s))
    require(episode.s['range'][0]<=p<=episode.s['range'][1],f'音轨投影 {p:.3f} 秒不在目标档')
    if e.get('basis')=='USER_ACCEPTED_FULL_AUDIO':
        from .workflow import require_audio
        accepted=require_audio(episode)
        require(accepted['audio_sha256']==e['accepted_audio_sha256'] and abs(total-accepted['seconds'])<0.01, '完整音轨与用户验收记录不符')
        return {'measured_narration_seconds':total,'projected_video_seconds':p,'projection_hash':projection_hash(episode.s),'relative_prediction_error':0.0,'basis':'USER_ACCEPTED_FULL_AUDIO'}
    if e.get('basis')=='DIRECT_FULL_AUDIO_TEXT_ESTIMATE':
        require(episode.s['range'][0]<=p<=episode.s['range'][1],f'实测全篇音频投影 {p:.3f} 秒不在目标档')
        return {'measured_narration_seconds':total,'projected_video_seconds':p,
                'projection_hash':projection_hash(episode.s),
                'relative_prediction_error':abs(total-e['audio_seconds'])/e['audio_seconds'],
                'basis':'DIRECT_FULL_AUDIO_MEASURED_AFTER_GENERATION'}
    if e.get('basis') == 'MEASURED_FULL_AUDIO_PENDING_CONTENT_REVIEW':
        require(abs(total - e['audio_seconds']) < 0.01, '当前音轨与预锁稿时长回执不一致')
        require(any(a.get('kind') == 'audio' and not a.get('stale')
                    and a.get('sha256') == e['measured_audio_sha256'] for a in episode.s.get('assets', {}).values()),
                '当前导入音轨与预锁稿哈希不一致')
        return {'measured_narration_seconds': total, 'projected_video_seconds': p,
                'projection_hash': projection_hash(episode.s), 'relative_prediction_error': 0.0,
                'basis': 'MEASURED_FULL_AUDIO_PENDING_CONTENT_REVIEW'}
    settings=episode.s['timing_calibration']['settings']
    receipts=episode.s.get('audio_receipts',[])
    for t in episode.s['audio_tasks']:
        a=episode.s['assets'][t['id']]
        matches=[r for r in receipts if r['id']==t['id'] and r['original_audio_hash']==a['sha256'] and r.get('synthesis_hash')==e['synthesis_hash']]
        require(matches and matches[-1].get('actual_settings')==settings,'音频实际生成设置/朗读合同待核；用 audio-settings 补证')
    return {'measured_narration_seconds':total,'projected_video_seconds':p,'projection_hash':projection_hash(episode.s),'relative_prediction_error':abs(total-e['audio_seconds'])/e['audio_seconds']}


def audio_settings(episode,data):
    require(data.get('evidence') and data.get('confirmed') is True,'需实际设置证据')
    e=validate_current(episode)
    rows=[r for r in episode.s.get('audio_receipts',[]) if r['id']==data['id'] and r['original_audio_hash']==data['audio_sha256']]
    require(rows,'没有匹配收件记录')
    require(data['settings']==episode.s['timing_calibration']['settings'],'设置漂移，须重新校准并核对音轨')
    rows[-1].update(actual_settings=data['settings'],settings_evidence=data['evidence'],synthesis_hash=e['synthesis_hash'])
    episode.save('核实音频实际生成设置')
    return rows[-1]


def use_profile(episode,data):
    """Reuse verified sample files by hash; keep the previous episode untouched."""
    from .core import Episode
    require(data.get('reason') and data.get('source_episode')!=episode.s['episode'],'须指定其他样音来源及采用理由')
    source=Episode(episode.root,data['source_episode']);c=copy.deepcopy(source.s.get('timing_calibration'))
    require(c and c['hash']==data.get('profile_hash') and c['hash']==digest({k:v for k,v in c.items() if k!='hash'}),'档案版本不符或已被修改')
    require(data.get('confirmed_settings')==c['settings'],'配音设置不同，必须重校准')
    for item in c['samples']:
        source.verify_file(item)
        copied=episode.copy_asset(source.path/item['path'],'校准')
        item.update(copied)
    c['reused_from']={'episode':source.s['episode'],'profile_hash':data['profile_hash'],'reason':data['reason']}
    c['hash']=digest({k:v for k,v in c.items() if k!='hash'})
    episode.s['timing_calibration']=c;episode.s.setdefault('timing_calibration_history',[]).append(copy.deepcopy(c));episode.s['estimate']=None
    episode.save('按哈希复用已核实同设置样音')
    return c
