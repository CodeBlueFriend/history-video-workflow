"""Independent, append-only publication observations; no publication side effects."""
import csv
from datetime import datetime
from statistics import median
from pathlib import Path
from .core import require, read, write, digest, file_hash, now

WINDOWS={'D1':(24,28),'D3':(72,80),'D7':(168,180)}


def path(root):return Path(root)/'运营记录/播放量对照.json'

def load(root):return read(path(root)) if path(root).exists() else {'posts':{},'observations':[],'corrections':[],'metrics':{}}

def key(data):
    require(all(isinstance(data.get(k),str) and data[k].strip() for k in ('platform','account_key','post_id')),'作品定位须用文本')
    return digest([data[k] for k in ('platform','account_key','post_id')])

def timestamp(value):
    try:d=datetime.fromisoformat(value)
    except (TypeError,ValueError):raise ValueError('时间必须为带偏移ISO8601')
    require(d.tzinfo is not None,'时间必须有偏移量');return d


def evidence(data,root=None):
    p=Path(data.get('evidence_file',''));require(p.is_file(),'缺实际截图或导出证据文件')
    require(data.get('evidence_kind') in ('manual_creator_dashboard','creator_export'),'证据类型无效')
    require(data.get('evidence_reference'),'缺少证据页/行定位')
    sha=file_hash(p)
    if root is not None:
        import shutil
        target=Path(root)/'运营记录/证据'/ (sha+p.suffix)
        target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists():shutil.copy2(p,target)
        require(file_hash(target)==sha, '归档证据已变化')
        return {'file':str(target.resolve()),'sha256':sha,'original_file':str(p.resolve())}
    return {'file':str(p.resolve()),'sha256':sha}


def register(episode,data):
    from .workflow import video_is_accepted
    require(video_is_accepted(episode),'登记实际发布需当前视频有效验收')
    k=key(data);timestamp(data['published_at'])
    require(data.get('video_sha256')==episode.s['export']['video']['sha256'],'发布成片版本不符')
    require(all(data.get(x) for x in ('experiment_id','pair_id','voice_profile','packaging_profile')),'缺少配对/制作条件')
    require(type(data.get('promoted')) is bool,'必须明确投流状态')
    ev=evidence(data,episode.root)
    s=load(episode.root);record={**data,'publication_evidence':ev,'episode':episode.s['episode'],'video_seconds':episode.s['export']['seconds'],'story_direction':episode.s.get('story_direction','LEGACY_UNCLASSIFIED'),'story_subtype':episode.s.get('story_subtype'),'narration_profile':episode.s.get('narration_profile'),'visual_mode':episode.s.get('active_visual_mode','MULTI_IMAGE')}
    if k in s['posts']:
        require(s['posts'][k]==record,'已有发布归因不同；用纠错记录，不覆盖');return {'reused':True,'post':record}
    s['posts'][k]=record;write(path(episode.root),s);return record


def metric(root,data):
    require(all(data.get(k) for k in ('view_metric_key','platform','surface','definition','scope')),'指标定义缺字段')
    s=load(root);k=data['view_metric_key']
    require(k not in s['metrics'] or s['metrics'][k]==data,'指标定义变化须新建键')
    s['metrics'][k]=data;write(path(root),s);return data


def import_rows(root,rows):
    s=load(root);added=[]
    for original in rows:
        data=dict(original)
        aliases={'episode_id':'episode','target_window':'window','captured_at':'collected_at','source_kind':'evidence_kind','source_ref':'evidence_file'}
        for old,new in aliases.items():
            if old in data: data[new]=data.pop(old)
        if data.get('evidence_file') and not data.get('evidence_reference'): data['evidence_reference']=data['evidence_file']
        for field in ('likes','comments','shares'):
            if data.get(field) not in (None,''): require(str(data[field]).isdigit(),field+'须非负整数')
        for field in ('avg_watch_seconds','completion_rate_pct'):
            if data.get(field) not in (None,''):
                import math
                value=float(data[field]);require(math.isfinite(value) and value>=0 and (field!='completion_rate_pct' or value<=100),field+'无效')
        k=key(data);require(k in s['posts'],'先登记作品')
        post=s['posts'][k]
        require(data['episode']==post['episode'] and timestamp(data['published_at'])==timestamp(post['published_at']),'作品或发布时间映射冲突')
        require(data['window'] in WINDOWS,'窗口须D1/D3/D7')
        collected=timestamp(data['collected_at']);ev=evidence(data,root)
        asof=timestamp(data['metric_as_of_at']) if data.get('metric_as_of_at') else None
        require(not asof or timestamp(post['published_at'])<=asof<=collected,'截止时刻无效')
        raw=data.get('view_count');count=None
        if raw is not None and raw!='':
            require(str(raw).isdigit(),'播放量须非负精确整数，近似值不能填整数栏');count=int(raw)
            require(asof and data.get('view_label') and data.get('view_count_raw'),'精确播放缺截止时刻或原值')
            definition=s['metrics'].get(data.get('view_metric_key'));require(definition and definition['platform']==data['platform'],'指标口径未登记或跨平台')
        else:require(data.get('unavailable_reason'),'缺失值须说明原因')
        age=(asof-timestamp(post['published_at'])).total_seconds()/3600 if asof else None
        low,high=WINDOWS[data['window']]
        record={**data,'post_key':k,'view_count':count,'evidence':ev,'age_hours':age,'window_valid':age is not None and low<=age<=high and count is not None}
        ident=digest(record)
        if any(x['id']==ident for x in s['observations']):continue
        conflicts=[o for o in s['observations'] if o['post_key']==k and o.get('metric_as_of_at')==data.get('metric_as_of_at') and o.get('view_metric_key')==data.get('view_metric_key') and o['view_count']!=count]
        require(not conflicts or (data.get('supersedes') in [o['id'] for o in conflicts] and data.get('correction_reason')),'同一截止时刻播放数冲突；须指定原记录与更正原因')
        record['id']=ident;s['observations'].append(record);added.append(ident)
    write(path(root),s);return {'added':added,'total':len(s['observations'])}


def import_csv(root,file):
    with Path(file).open(encoding='utf-8-sig',newline='') as f:return import_rows(root,list(csv.DictReader(f)))


def report(root):
    s=load(root);superseded={o.get('supersedes') for o in s['observations']};groups={};excluded=[];available=0
    for k,p in s['posts'].items():
        obs=[o for o in s['observations'] if o['post_key']==k and o['window']=='D7' and o['window_valid'] and o['id'] not in superseded]
        if not obs:excluded.append({'post':k,'reason':'D7缺失/超窗/非精确值'});continue
        verified=[]
        for o in obs:
            f=Path(o['evidence']['file'])
            if f.is_file() and file_hash(f)==o['evidence']['sha256']:verified.append(o)
        if not verified:excluded.append({'post':k,'reason':'原始证据缺失或哈希变化'});continue
        o=min(verified,key=lambda x:x['age_hours']);available+=1
        reason=[]
        if p.get('promoted') or p.get('deviations') or p.get('repost_of'):reason.append('投流/制作偏离/重发')
        if not 1200<=p['video_seconds']<=1500:reason.append('非20—25分钟主对照档')
        if p['story_direction'] not in ('HISTORICAL_FIGURE','FOLK_CASE_STORY') or not p.get('narration_profile'):reason.append('方向/风格版本未知')
        if reason:excluded.append({'post':k,'reason':reason});continue
        group=(p['platform'],p['account_key'],p['experiment_id'],p['pair_id'])
        groups.setdefault(group,[]).append((p,o))
    cohorts={}
    for group,items in groups.items():
        if len(items)!=2 or {p['story_direction'] for p,o in items}!={'HISTORICAL_FIGURE','FOLK_CASE_STORY'}:
            excluded.append({'pair':group,'reason':'未形成完整双方向配对'});continue
        items.sort(key=lambda x:x[0]['story_direction']=='FOLK_CASE_STORY');(a,ao),(b,bo)=items
        comparable=all(a.get(k)==b.get(k) for k in ('visual_mode','voice_profile','packaging_profile','narration_profile'))
        if not comparable or abs(a['video_seconds']-b['video_seconds'])>180 or abs(ao['age_hours']-bo['age_hours'])>4 or ao['view_metric_key']!=bo['view_metric_key']:
            excluded.append({'pair':group,'reason':'制作条件/口径/时长/年龄差不可比'});continue
        cohort=(group[0],group[1],group[2],ao['view_metric_key'],digest(a['narration_profile']),a['visual_mode'],a['voice_profile'],a['packaging_profile'])
        cohorts.setdefault(cohort,[]).append({'pair_id':group[3],'figure':ao['view_count'],'folk_case':bo['view_count'],'difference':bo['view_count']-ao['view_count'],'observation_ids':[ao['id'],bo['id']]})
    results=[]
    for cohort,pairs in cohorts.items():
        ma=median(p['figure'] for p in pairs);mb=median(p['folk_case'] for p in pairs);wins=sum(p['difference']>0 for p in pairs);losses=sum(p['difference']<0 for p in pairs)
        conclusion='现有样本不足以判断'
        if len(pairs)>=6:
            if mb>ma and wins>len(pairs)/2:conclusion='本轮方向2初步领先'
            elif ma>mb and losses>len(pairs)/2:conclusion='本轮方向1初步领先'
        results.append({'cohort':cohort,'valid_pairs':len(pairs),'figure_median':ma,'folk_case_median':mb,'wins':wins,'losses':losses,'ties':len(pairs)-wins-losses,'pairs':pairs,'conclusion':conclusion})
    return {'planned_pairs':sum(len(p['pairs']) for p in s.get('plans',{}).values()),'published':len(s['posts']),'d7_available':available,'cohorts':results,'excluded':excluded,'conclusion':'现有样本不足以判断' if not results else '按各独立同口径组查看','production_state_changed':False}


def plan(root,data):
    require(data.get('experiment_id') and data.get('pairs') and data.get('rules'),'实验须明确分组与口径')
    s=load(root);plans=s.setdefault('plans',{});ident=data['experiment_id']
    require(ident not in plans or plans[ident]==data,'已预登记实验变更须另建编号')
    plans[ident]=data;write(path(root),s);return data


def correct(root,data):
    s=load(root);k=key(data);require(k in s['posts'],'未知作品')
    require(data.get('reason') and data.get('changes'),'纠错须有原因和具体字段')
    ev=evidence(data,root)
    allowed={'story_direction','story_subtype','narration_profile','promoted','deviations','voice_profile','packaging_profile','visual_mode'}
    require(set(data['changes'])<=allowed,'不能用归因纠错更换作品身份或媒体版本')
    old=dict(s['posts'][k]);s['posts'][k].update(data['changes'])
    s['corrections'].append({'post_key':k,'before':old,'after':s['posts'][k],'reason':data['reason'],'evidence':ev,'at':now()})
    write(path(root),s);return s['corrections'][-1]
