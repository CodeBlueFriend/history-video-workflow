"""Narration contracts and evidence maps; editorial judgment stays explicit."""
from .core import require, digest, write
from . import editorial

PROFILE={'id':'STORYTELLER_ZH','version':3,'greeting':'各位朋友，大家好，欢迎来到长灯说史。',
         'case_orientation_required':True,
         'focus':{'HISTORICAL_FIGURE':'有据的选择、行动与代价','CASE':'指控、供述、调查、拟判、复审和执行分别归属','FOLK_STORY':'开场交代流传版本，异文分列'},
         'review_checks':['主题先于问候','案件开场先交代朝代或时代、地点，主要人物身份关系及眼前处境；名人也不能省略','人物身份与关系清楚，官称用白话就地解释，不编造生平','每段推动行动或信息','反差与对白有据','结果回应主问题','致谢独立','证据和配音说明不进正文','用自然标点保持意群，默认零标签，实际听审另验']}


def validate_orientation(state, mapping):
    if state.get('story_subtype')!='CASE' or not state.get('narration_profile',{}).get('case_orientation_required'):
        return
    orientation=mapping.get('case_orientation') or {}
    paras={p['id']:p['text'] for p in state['script']['paragraphs']}
    opening={p['id'] for p in state['script']['paragraphs'][:6]}
    def evidence(item, label, early=False):
        require(isinstance(item,dict), '案件背景缺少'+label)
        pid=item.get('paragraph');quote=item.get('quote')
        require(pid in paras and isinstance(quote,str) and quote.strip() and quote in paras[pid], label+'须绑定正文实际文字')
        require(not early or pid in opening, label+'须在开场前六段交代')
        require(item.get('sources') and set(item['sources'])<=set(state['sources']), label+'缺少已登记来源')
    evidence(orientation.get('era'),'年代',True)
    import re
    require(re.search(r'朝|代|年|世纪|时期',orientation['era']['quote']), '案件年代须明确时代或纪年')
    evidence(orientation.get('place'),'地点',True)
    people=orientation.get('people')
    require(isinstance(people,list) and people, '案件须登记主要人物入场依据')
    for person in people:
        require(all(person.get(k) for k in ('name','identity','relation','situation')), '人物背景须有身份、关系与眼前处境')
        evidence(person,'人物入场')
        require(person['name'] in paras[person['paragraph']], '人物入场段落未出现姓名')


def validate_map(episode, *, importing=False):
    s=episode.s
    if not s.get('narration_profile'):return
    require(s.get('script'), '尚无口播正文，无法核对段落证据表')
    m=s.get('paragraph_evidence') or {}
    require(m.get('script_hash')==digest(s['script']['text']),'段落证据表未绑定当前正文')
    require(m.get('profile_hash')==digest(s['narration_profile']),'说书规则版本不同')
    rows=m.get('paragraphs',[]);paras=s['script']['paragraphs']
    require(len(rows)==len(paras),'段落映射数量不符')
    for p,row in zip(paras,rows):
        require(row.get('id')==p['id'] and row.get('text_hash')==digest(p['text']),'段落移动或文字变化，须重核映射')
        require(row.get('nature') in ('FACT','ALLEGATION','JUDICIAL_OPINION','LEGEND','INFERENCE','RECONSTRUCTION','GREETING_CLOSING'),'段落属性无效')
        require('qualifications' in row and 'sources' in row and 'claims' in row,'段落边界记录不完整')
        require(set(row['claims'])<=set(s['claims']) and set(row['sources'])<=set(s['sources']),'未知主张或来源')
        if row['nature']!='GREETING_CLOSING':require(row['claims'] and row['sources'],'故事段落需主张和来源')
    text=s['script']['text'];g=s['narration_profile']['greeting']
    require(text.find(g)>0,'主题须先于固定问候')
    closing=s.get('writing_rules',{}).get('closing',{}).get('text')
    if closing:require(paras[-1]['text']==closing,'致谢须为独立末段')
    import re
    require(not re.search(r'<#|\[SRC\d+\]|\[C\d+\]|\d\d:\d\d|【(?:语气|配音|章节)',text),'口播混入元数据/配音标记')
    if s.get('story_subtype')=='FOLK_STORY':require(m.get('version_disclosure') and m['version_disclosure'] in text,'民间故事须在正文交代版本')
    validate_orientation(s,m)
    if editorial.enabled(s):
        require(m.get('basis_hash') == episode.stage_signature('outline'), '段落证据表须绑定当前资料和章节预算')
        require(text.count(g) == 1 and text.split(g)[0].strip(), '主题须在唯一的问候前')
        reverse = editorial.bindings(s, rows)
        for cid, ids in reverse.items():
            require(ids, cid + ' 未被正文采用，请移至备查资料或补齐映射')
            if not importing:
                require(s['claims'][cid].get('paragraphs') == ids, cid + ' 段落索引与正文证据表不一致')
        return reverse


def import_map(episode,data):
    require(episode.s.get('narration_profile') and isinstance(data, dict), '缺少说书配置或段落表格式错误')
    if editorial.enabled(episode.s):
        from .workflow import writer_ready
        writer_ready(episode)
    previous=episode.s.get('paragraph_evidence')
    if previous == data:
        validate_map(episode)
        return {'reused': True, 'script_hash': data['script_hash']}
    episode.editable(None)
    episode.s['paragraph_evidence']=data
    try:reverse = validate_map(episode, importing=True)
    except Exception:
        episode.s['paragraph_evidence']=previous;raise
    if reverse:
        for cid, ids in reverse.items():
            episode.s['claims'][cid]['paragraphs'] = ids
        episode.invalidate('evidence')
    episode.s.setdefault('paragraph_evidence_history',[]).append(data)
    episode.save('保存正文段落证据映射')
    return {'paragraphs':len(data['paragraphs']),'script_hash':data['script_hash']}


def writer_packet(episode):
    from .workflow import writer_ready
    writer_ready(episode)
    s=episode.s
    packet={k:s.get(k) for k in ('title','storyline','timeline','story_direction','story_subtype','narration_profile','writing_rules','outline','chapter_budget','sources','claims','disputes','creative_brief','range')}
    if editorial.enabled(s):
        packet['assignment'] = editorial.assignment(s)
    packet.update(input_hash=episode.signature(),required_outputs=['纯口播正文','paragraph_evidence','独立朗读附表'],execution='WAITING_EXECUTOR')
    p=episode.path/'03_审核记录/独立任务'/('writer_'+digest(packet)[:12]+'.json');write(p,packet)
    return {'packet':str(p),'input_hash':packet['input_hash']}


def chapters(episode,data):
    if episode.s.get('chapter_budget') == data:
        return data
    episode.editable(None)
    require(data.get('outline_hash')==digest(episode.s['outline']),'章节预算对应旧提纲')
    require(data.get('chapters'),'缺章节')
    for row in data['chapters']:
        require(all(row.get(k) for k in ('id','listener_knows','new_information','claims','transition','units')),'章节预算字段不完整')
        require(set(row['claims'])<=set(episode.s['claims']),'章节引用未知主张')
        nums=row['units'];require(len(nums)==3 and all(type(n)==int for n in nums) and 0<nums[0]<=nums[1]<=nums[2],'章节字数预算无效')
    if editorial.enabled(episode.s):
        editorial.chapter_checks(data)
        episode.invalidate('evidence')
        episode.s.pop('paragraph_evidence', None)
    episode.s['chapter_budget']=data;episode.s['stage_reviews'].pop('outline',None)
    episode.save('采用章节证据与字数预算')
    return data
