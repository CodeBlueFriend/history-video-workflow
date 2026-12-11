"""Versioned research library. Imported leads never become reviewed candidates."""
import csv
import json
import sqlite3
from pathlib import Path
from contextlib import contextmanager
from .core import require, digest, read, write, now, file_hash

KINDS = ('case', 'seed', 'document', 'passage', 'claim_evidence', 'collection', 'sweep')


def location(root):
    return Path(root) / '01_选题库/资料检索库/library.sqlite3'


@contextmanager
def connect(root, writable=False):
    path = location(root)
    if writable:
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path, timeout=10)
        db.executescript('''CREATE TABLE IF NOT EXISTS records(kind TEXT,id TEXT,revision TEXT,body TEXT,created_at TEXT, PRIMARY KEY(kind,id,revision));
        CREATE TABLE IF NOT EXISTS heads(kind TEXT,id TEXT,revision TEXT, PRIMARY KEY(kind,id));
        CREATE TABLE IF NOT EXISTS replenishments(scope TEXT PRIMARY KEY,body TEXT);''')
    else:
        require(path.exists(), '资料库未导入；运行 library-import')
        db = sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)
    try:
        yield db
        if writable: db.commit()
    except Exception:
        if writable: db.rollback()
        raise
    finally:
        db.close()


def put(db, kind, ident, body):
    require(kind in KINDS and isinstance(ident, str) and ident.strip(), '资料类型或编号无效')
    revision = digest(body)
    db.execute('INSERT OR IGNORE INTO records VALUES(?,?,?,?,?)', (kind,ident,revision,json.dumps(body,ensure_ascii=False),now()))
    db.execute('INSERT INTO heads VALUES(?,?,?) ON CONFLICT(kind,id) DO UPDATE SET revision=excluded.revision', (kind,ident,revision))
    return revision


def query(root, kind=None, keyword='', revision=None, ident=None):
    if not location(root).exists(): return []
    with connect(root) as db:
        if revision:
            rows=db.execute('SELECT kind,id,revision,body FROM records WHERE revision=?',(revision,)).fetchall()
        else:
            rows=db.execute('SELECT r.kind,r.id,r.revision,r.body FROM records r JOIN heads h USING(kind,id,revision)').fetchall()
    return [{'kind':k,'id':i,'revision':r,'data':json.loads(b)} for k,i,r,b in rows
            if (not kind or k==kind) and (not ident or i==ident) and (not keyword or keyword.casefold() in b.casefold())]


def import_bundle(root, folder):
    folder=Path(folder)
    manifest=read(folder/'文件清单.json')
    for row in manifest['files']:
        p=(folder/row['path']).resolve()
        require(p.is_relative_to(folder.resolve()) and p.is_file() and file_hash(p)==row['sha256'], '交接包哈希失败：'+row['path'])
    corpus=read(folder/'case_kb/案件语料.json')
    seeds=list(csv.DictReader((folder/'materials/stories.csv').open(encoding='utf-8-sig')))
    sources=list(csv.DictReader((folder/'materials/story_sources.csv').open(encoding='utf-8-sig')))
    with connect(root, True) as db:
        for case in corpus['cases']:
            if not db.execute('SELECT 1 FROM heads WHERE kind=? AND id=?',('case',case['case_id'])).fetchone():
                put(db,'case',case['case_id'],{'case':case,'release':corpus['release'],'origin':'IMPORTED_HANDOFF','local_verification':'NOT_VERIFIED'})
            for source in case['sources']:
                doc={'title':source['title'],'collection_id':source['publisher'],'locator':source['locator'],'edition':corpus['release'],'origin_group':source['origin_group'],'url':source['url'],'access':'CATALOG_ONLY','imported_access_claim':source['access'],'local_verification':'NOT_VERIFIED','case_id':case['case_id'],'source_id':source['id'],'rights':{k:{'status':'UNKNOWN'} for k in ('research_copy','project_share','public_image','public_quote')}}
                ident=case['case_id']+':'+source['id']
                if not db.execute('SELECT 1 FROM heads WHERE kind=? AND id=?',('document',ident)).fetchone():put(db,'document',ident,doc)
            if not case.get('seed_id'):
                seed={'title':case['title'],'case_id':case['case_id'],'story_direction':'FOLK_CASE_STORY','story_subtype':'CASE','length_note':case['length_note']}
                if not db.execute('SELECT 1 FROM heads WHERE kind=? AND id=?',('seed',case['case_id'])).fetchone():put(db,'seed',case['case_id'],{'seed':seed,'status':'PENDING_REVIEW','capacity_verified':False})
        for seed in seeds:
            if not db.execute('SELECT 1 FROM heads WHERE kind=? AND id=?',('seed',seed['seed_id'])).fetchone():
                put(db,'seed',seed['seed_id'],{'seed':seed,'sources':[x for x in sources if x['source_id'] in seed['source_ids'].split(',')],'status':'PENDING_REVIEW','capacity_verified':False})
    import shutil
    dest=Path(root)/'01_选题库/案件知识库'/corpus['release']
    for name in ('case_kb.py','schema.sql','案件语料.json','案件知识库.sqlite3','案件知识库索引与接入.md','长灯说史_案件档案.md'):
        source=folder/'case_kb'/name; target=dest/name
        if target.exists(): require(file_hash(target)==file_hash(source), '已存在版本不同，不能覆盖')
        else:
            target.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(source,target)
    return {'cases':len(corpus['cases']),'seeds':len(seeds),'status':'IMPORTED_NOT_REVIEWED','case_directory':str(dest)}


def import_record(root, data):
    kind, ident, body=data['kind'],data['id'],data['data']
    if kind=='document':
        for key in ('title','collection_id','locator','edition','origin_group','access','rights'):
            require(body.get(key), '文书缺少 '+key)
        require(body['access'] in ('CATALOG_ONLY','OPENED_TEXT','OPENED_IMAGE','RESTRICTED','UNAVAILABLE'), '访问级别无效')
        for permission in ('research_copy','project_share','public_image','public_quote'):
            require(permission in body['rights'], '须分别记录许可 '+permission)
    if kind=='passage':
        for key in ('document_id','document_revision','locator','text','text_type','proofread','reviewer'):
            require(key in body, '证据段缺少 '+key)
        require(query(root,'document',revision=body['document_revision'],ident=body['document_id']), '文书版本不存在')
        require(body['text_type'] in ('OCR','TRANSCRIPTION','PARAPHRASE'), '文本类型无效')
        require(not body['proofread'] or (body['reviewer'] and body.get('proofreading_evidence')), '校录须有实际依据')
    if kind=='claim_evidence':
        require(body.get('case_id') and body.get('claim_id') and body.get('speaker') and body.get('judicial_stage'), '主张缺少归属或司法阶段')
        require(body.get('stance') in ('SUPPORTS','CONTRADICTS','CONTEXT_ONLY'), '证据关系无效')
        require(query(root,'passage',revision=body.get('passage_revision'),ident=body.get('passage_id')), '证据段版本不存在')
    if kind=='seed' and body.get('status')=='READY':
        validate_ready(root,body)
    with connect(root,True) as db: revision=put(db,kind,ident,body)
    return {'kind':kind,'id':ident,'revision':revision}


def validate_ready(root, body):
    from .topics import validate_options
    option=body.get('candidate')
    require(option and body.get('capacity_verified') is True and body.get('reviewer') and body.get('review_evidence'), '可立项题须有容量与审核依据')
    validate_options({'id':'library-check','story_direction':option.get('story_direction'),'options':[option]},minimum_count=1)
    require(body.get('passages'), '可立项题须绑定已核证据段')
    for ref in body['passages']:
        current=query(root,'passage',ident=ref['id'])
        require(current and current[0]['revision']==ref['revision'],'证据段已更新，需复核')
        rows=query(root,'passage',revision=ref['revision'],ident=ref['id'])
        require(rows and rows[0]['data'].get('proofread') and rows[0]['data'].get('text_type')!='OCR', '未校OCR或缺证据段不能立项')
        passage=rows[0]['data'];docs=query(root,'document',ident=passage['document_id'])
        require(docs and docs[0]['revision']==passage['document_revision'] and docs[0]['data']['access'] in ('OPENED_TEXT','OPENED_IMAGE'), '上游文书已变或受限，需复核')


def inventory(root, direction=None, subtype=None):
    from .story_history import check
    rows=query(root,'seed'); result=[]; identities=set()
    used={s.get('creative_brief',{}).get('selected',{}).get('case_id') for p in Path(root).glob('EP*/00_项目记录/工作台状态.json') if (s:=read(p)).get('production_kind')!='SAMPLE'}
    for row in rows:
        body=row['data'];seed=body.get('candidate') or body.get('seed',{})
        if direction and seed.get('story_direction')!=direction: continue
        if subtype and seed.get('story_subtype')!=subtype: continue
        status=body.get('status','PENDING_REVIEW');reason=[];identity=seed.get('case_id') or row['id']
        if identity in identities:continue
        identities.add(identity)
        if status=='READY':
            try:
                validate_ready(root,body)
                require(identity not in used, '同案已用')
                require(check(root,seed['story'])['status']=='NO_MATCH_FOUND', '故事历史需复核')
            except ValueError as exc: status='REVIEW_REQUIRED';reason=[str(exc)]
        result.append({**row,'current_status':status,'blockers':reason})
    return {'rows':result,'ready_count':sum(r['current_status']=='READY' for r in result),'total_identities':len(result)}


def replenish(root, data):
    scope=data.get('scope');require(scope, '补库须指定范围')
    with connect(root,True) as db:
        db.execute('BEGIN IMMEDIATE')
        old=db.execute('SELECT body FROM replenishments WHERE scope=?',(scope,)).fetchone()
        if old and data.get('renew'):
            prior=json.loads(old[0]);require(prior['state']!='RUNNING' and prior['requests_used']>=prior['budget'] and data.get('reason'),'仅预算耗尽且无运行调用时可有据续批')
            data={**data,'cursor':prior['cursor']}
        if old and not data.get('renew') and json.loads(old[0])['state'] not in ('DONE','CANCELLED'):
            return {**json.loads(old[0]),'reused':True}
        if old: put(db,'sweep',scope,json.loads(old[0]))
        budget=data.get('budget',8);require(type(budget)==int and 0<budget<=50,'补库预算须为1—50次请求')
        record={'scope':scope,'operation_id':digest([scope,now()]),'state':'PENDING','cursor':data.get('cursor'), 'budget':budget,'requests_used':0,'created_at':now(),'receipts':[], 'resume_on':'replenish-import','stop_reason':'需要实际检索执行者；未执行外部请求'}
        db.execute('INSERT OR REPLACE INTO replenishments VALUES(?,?)',(scope,json.dumps(record,ensure_ascii=False)))
    return record


def replenish_import(root,data):
    with connect(root,True) as db:
        db.execute('BEGIN IMMEDIATE');row=db.execute('SELECT body FROM replenishments WHERE scope=?',(data['scope'],)).fetchone()
        require(row,'未知补库任务');old=json.loads(row[0]);require(data.get('operation_id')==old['operation_id'],'任务版本不同')
        receipt=digest(data)
        if receipt in old['receipts']: return {**old,'reused':True}
        n=data.get('requests_used');require(type(n)==int and old['requests_used']<=n<=old['budget'],'累计请求超过限额或倒退')
        require(data.get('evidence') and data.get('state') in ('PARTIAL','FAILED','DONE','WAITING_EXTERNAL'),'补库回执缺少实际证据/状态')
        old.update({k:data[k] for k in ('state','requests_used','cursor','stop_reason')});old['receipts'].append(receipt)
        old.setdefault('history',[]).append(data)
        db.execute('UPDATE replenishments SET body=? WHERE scope=?',(json.dumps(old,ensure_ascii=False),data['scope']))
    return old


def assert_public_image(root, ref):
    rows=query(root,'document',revision=ref['revision'],ident=ref['id']);require(rows,'缺少来源版本')
    right=rows[0]['data']['rights']['public_image']
    require(isinstance(right,dict) and right.get('status')=='ALLOWED' and right.get('evidence'), '未获公开视频影像授权')


def sweep_run(root, data, fetcher=None):
    """Bounded explicit public-text sweep. No permissions are inferred from HTTP 200."""
    import subprocess
    from urllib.parse import urlsplit
    from .core import exclusive
    scope=data['scope'];collection=query(root,'collection',ident=data['collection_id'])
    require(collection,'先登记馆藏入口与有界URL清单')
    urls=collection[0]['data'].get('urls',[]);require(urls and len(urls)<=50,'馆藏需1—50个明确URL')
    for url in urls:
        parsed=urlsplit(url);require(parsed.scheme=='https' and parsed.hostname and not parsed.username,'只接受明确的HTTPS公开入口')
    with exclusive(root):
        task=replenish(root,{'scope':scope,'budget':data.get('budget',8),'cursor':0})
        require(task['state']!='RUNNING','补库已被领取，先核查上次请求回执')
        with connect(root,True) as db:
            task['state']='RUNNING';db.execute('UPDATE replenishments SET body=? WHERE scope=?',(json.dumps(task,ensure_ascii=False),scope))
    fetcher=fetcher or (lambda url:subprocess.run(['curl','-fLsS','--max-time','25','https://r.jina.ai/'+url],capture_output=True,text=True,check=True).stdout)
    cursor=int(task.get('cursor') or 0);used=task['requests_used'];outputs=[];stop='BUDGET_EXHAUSTED';state='PARTIAL'
    while cursor<len(urls) and used<task['budget']:
        url=urls[cursor];used+=1
        try:
            text=fetcher(url);require(text.strip(),'EMPTY_RESPONSE')
            if any(x in text[:1500].lower() for x in ('captcha','access denied','just a moment')):raise ValueError('ACCESS_CHALLENGE')
            # Keep a receipt and index, not unrestricted copies of collection images.
            body={'title':text.splitlines()[0][:200],'collection_id':data['collection_id'],'locator':url,'edition':'web-'+now(),'origin_group':url,'url':url,'access':'CATALOG_ONLY','response_sha256':digest(text),'checked_at':now(),'review_state':'NEEDS_TEXT_REVIEW','rights':{k:{'status':'UNKNOWN'} for k in ('research_copy','project_share','public_image','public_quote')}}
            ident='WEB-'+digest(url)[:20]
            current=query(root,'document',ident=ident)
            if current and current[0]['data'].get('response_sha256')==body['response_sha256']:out={'id':ident,'revision':current[0]['revision'],'reused':True}
            else:out=import_record(root,{'kind':'document','id':ident,'data':body})
            outputs.append({'url':url,'record':out,'response_sha256':digest(text)});cursor+=1
        except (ValueError,OSError,subprocess.SubprocessError) as exc:
            stop=type(exc).__name__+': '+str(exc);state='FAILED';break
    if cursor==len(urls):state='DONE';stop='PLANNED_URLS_VISITED_TEXT_REVIEW_PENDING'
    receipt={'scope':scope,'operation_id':task['operation_id'],'state':state,'requests_used':used,'cursor':cursor,'stop_reason':stop,'evidence':outputs or [{'error':stop}],'collection_revision':collection[0]['revision']}
    with exclusive(root):return replenish_import(root,receipt)
