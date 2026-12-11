"""Independent story direction, discovery origin and visual choice."""
from .core import read, require

DIRECTIONS=('HISTORICAL_FIGURE','FOLK_CASE_STORY')
SUBTYPES=('CASE','FOLK_STORY')


def enabled(root):
    p=root/'00_项目配置/工作台配置.json'
    return p.exists() and read(p).get('workflow_policy_version',0)>=8


def validate(direction,subtype=None):
    require(direction in DIRECTIONS,'请选择1历史名人故事或2民间故事与案件')
    require(subtype is None or (direction=='FOLK_CASE_STORY' and subtype in SUBTYPES),'方向/子类不匹配')


def menu():
    return {'phase':'AWAITING_DIRECTION','run_state':'WAITING_USER','choices':[{'id':'1','direction':DIRECTIONS[0],'title':'历史名人故事'},{'id':'2','direction':DIRECTIONS[1],'title':'民间故事与案件'}], 'radar_called':False,'resume_on':'start --direction 1|2 [--subtype CASE|FOLK_STORY]'}


def normalize(value):return {'1':DIRECTIONS[0],'2':DIRECTIONS[1]}.get(value,value)


def validate_candidate(option,direction,subtype=None):
    validate(direction,subtype)
    require(option.get('story_direction',direction)==direction,'批次与候选方向不符')
    kind=option.get('story_subtype')
    if direction=='FOLK_CASE_STORY':
        require(kind in SUBTYPES and (not subtype or kind==subtype),'候选子类不符')
        if kind=='FOLK_STORY':require(option.get('version_source') and option.get('veracity_type') in ('LEGEND','FOLK_STORY','LITERARY'),'民间故事须标版本及传说/文学边界')
        if kind=='CASE':require(option.get('case_id'),'案件须有稳定case_id')
    else:require(option.get('celebrity_relation'),'名人线缺可查名人关系')
    require(option.get('capacity_evidence') and option.get('evidence_gaps') is not None,'缺少可核容量与证据缺口')
