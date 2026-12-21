"""Opt-in defaults upgrade. Never rewrite existing episode states."""
import copy
from pathlib import Path
from .core import read,write,digest,now,require
from .narration import PROFILE


def upgrade(root):
    p=Path(root)/'00_项目配置/工作台配置.json';settings=read(p)
    if settings.get('workflow_policy_version') == 8:
        return upgrade_editor(root)
    changes={}
    for name in ('工作台配置','文稿编写规则','内容选题偏好','制作规划配置'):
        source=Path(root)/'00_项目配置'/(name+'.json')
        if not source.exists():continue
        data=read(source);write(Path(root)/'00_项目配置/V8迁移前'/(name+'_'+digest(data)[:12]+'.json'),data)
        original=copy.deepcopy(data)
        if name=='工作台配置':data.update(workflow_policy_version=8,default_start='DIRECTION_MENU')
        elif name=='文稿编写规则':
            data['version']=max(6, data.get('version', 0))
            data.setdefault('narration_profile', PROFILE)
            data['direction_rules']=PROFILE['focus'];data['paragraph_evidence_required']=True
        elif name=='内容选题偏好':
            data['direction_policy']={'default_start':'DIRECTION_MENU','direct_topic_default':'HISTORICAL_FIGURE','celebrity_required_only':'HISTORICAL_FIGURE','folk_subtypes':['CASE','FOLK_STORY']}
        elif name=='制作规划配置':
            for entry in data.get('optional_versions',{}).values():entry['covers']=5
        write(source,data);changes[name]={'before':digest(original),'after':digest(data)}
    replenishment=Path(root)/'00_项目配置/持续供题配置.json'
    if not replenishment.exists():write(replenishment,{'weekly_case_publications':None,'low_water_multiplier':4,'target_multiplier':8,'request_budget':8,'auto_replenish':True})
    result={'version':8,'at':now(),'changes':changes,'old_episodes_changed':False,'legacy_direction':'LEGACY_UNCLASSIFIED','real_end_to_end':'NOT_VERIFIED',
            'editor': upgrade_editor(root)}
    write(Path(root)/'00_项目配置/V8迁移记录.json',result)
    return result


def upgrade_editor(root):
    """Existing V8 workspaces keep custom voice, greeting, closing and case settings."""
    from .core import TEMPLATE
    from .writing import DEFAULTS, RULES
    template = Path('03_规则与模板/长灯说史_文稿结构模板.md')
    destination = Path(root) / template
    if not destination.exists():
        write(destination, (TEMPLATE / template).read_text(encoding='utf-8'))
    path = Path(root) / RULES
    rules = read(path) if path.exists() else {}
    if rules.get('version', 0) >= 13:
        return {'reused': True, 'old_episodes_changed': False}
    backup = path.parent / '文稿规则历史' / ('v013前_' + digest(rules)[:12] + '.json')
    if not backup.exists():
        write(backup, rules)
    merged = {**copy.deepcopy(DEFAULTS), **rules, 'version': 13}
    merged['story_editor'] = DEFAULTS['story_editor']
    profile = {**PROFILE, **rules.get('narration_profile', {})}
    profile.update(version=PROFILE['version'], review_checks=PROFILE['review_checks'])
    merged['narration_profile'] = profile
    merged.pop('default_narration_profile', None)
    merged['oral_economy'].pop('pause_seconds', None)
    merged['case_orientation']['pacing'] = DEFAULTS['case_orientation']['pacing']
    write(path, merged)
    return {'reused': False, 'old_episodes_changed': False, 'writing_version': 13,
            'backup': str(backup)}
