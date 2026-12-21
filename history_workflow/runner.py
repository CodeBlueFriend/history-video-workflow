"""Bounded local continuation. External review is an explicit waiting boundary."""
from .core import Episode, WorkflowError, digest, exclusive, read, write, now, require
from .workflow import derive, writer_ready


def action(episode):
    s=episode.s;view=derive(episode);kind=view['action_type'];state='WAITING_EXTERNAL';reason='需要真实研究/写作/审核执行者'
    if view['phase']=='RESEARCH_AND_OUTLINE':
        kind='research-review'
        if not all(s.get(key) for key in ('sources', 'claims', 'outline')):
            reason='缺少来源、主张或提纲，先导入本集资料'
        elif s.get('timing_contract_version') and (s.get('chapter_budget') or {}).get('outline_hash') != digest(s['outline']):
            reason='来源、主张与提纲已导入，先登记当前提纲的章节预算'
        else:
            reason='；'.join(item for item in view['blocked_by'] if item != '尚无口播正文')
    elif view['phase']=='SCRIPT_REVIEW':
        if not s.get('script'):
            kind='writer-task';reason='写稿任务已具备时可交给Codex执行；尚无自动写作服务'
        elif kind in ('paragraph-evidence', 'timing'):
            reason='；'.join(view['blocked_by'])
            if kind == 'timing' and not s.get('estimate'):
                state = 'RUNNABLE'
        elif kind == 'review-packet' and s.get('writing_rules',{}).get('story_editor'):
            reason='；'.join(view['blocked_by'])
        elif (s.get('timing_contract_version') and not s.get('timing_calibration')
              and not s.get('direct_audio_policy')
              and (s.get('user_audio_acceptance') or {}).get('status') != 'USER_ACCEPTED_AS_AUDIO_ACCEPTANCE'):
            kind='timing-calibrate';state='WAITING_USER';reason='需要真实MiniMax代表样音与设置、试听证据'
        elif not episode.blockers():kind='lock';state='RUNNABLE';reason='当前审核和时长通过，可完成锁稿交接'
        else:kind='review-packet';reason='；'.join(episode.blockers())
    elif view['phase']=='WAITING_USER_AUDIO':
        if s.get('lock_operation', {}).get('pending'):kind='lock';state='RUNNABLE';reason='恢复锁稿后尚未完成的本地交付步骤'
        elif not s.get('formal_audio_task'):kind='minimax-package';state='RUNNABLE';reason='补齐正式配音文件'
        else:
            from .layout import episode_directory
            inbox=episode_directory(episode)/'02_音频素材/待导入'
            from .intake import EXTENSIONS
            ready=[p for p in inbox.glob('*') if p.is_file() and not p.is_symlink() and p.suffix.lower() in EXTENSIONS and not p.name.startswith('.')]
            kind='audio-arrived' if ready else 'wait-web-audio';state='RUNNABLE' if ready else 'WAITING_USER';reason='接收实际音频' if ready else '等待用户生成正式网页配音并放入待导入目录'
    elif view['phase']=='AUDIO_IMPORT_REVIEW':
        try:episode.audio_ready();kind='audio-accept';state='RUNNABLE';reason='当前音频内容/听审/时长证据齐备'
        except WorkflowError as exc:kind='verify-asset';state='WAITING_USER';reason=str(exc)
    elif view['phase']=='LOCAL_DELIVERY_READY':
        kind='deliver';state='RUNNABLE';reason='完成当前整包桌面交付'
    elif view['phase']=='PREVIEW_REVIEW':state='WAITING_USER';reason='等待当前成片逐项证据及真实全片通看/听审'
    elif view['phase']=='ARTICLE_AND_LOCAL_PACKAGE':reason='需要实际文章改写/审核和发布资料，不能以空包完成'
    else:reason='视觉/剪辑需真实工具执行并回传文件；PENDING不表示完成'
    unknown=[j for j in s.get('external_jobs',[]) if j.get('state')=='RUNNING']
    if unknown:
        state='WAITING_EXTERNAL';reason='已有外部任务运行或结果未知；先按job_id核对供应商回执，禁止重新领取'
    fingerprint=digest({'content':episode.signature(),'production':episode.production_hash(),'phase':view['phase'],'action':kind,'formal':s.get('formal_audio_task')})
    return {'action_id':digest([s['episode'],kind,fingerprint]),'episode_id':s['episode'],'action_type':kind,'actor':'LOCAL' if state=='RUNNABLE' else 'USER_OR_CODEX','input_fingerprint':fingerprint,'expected_outputs':[kind+' 当前真实文件及回执'],'completion_predicate':'实际文件哈希与当前阶段门禁通过','run_state':state,'stop_reason':reason,'resume_on':'run-until-blocked --episode '+s['episode'],'input_paths':[str(episode.state_path)]}


def run(root,name,max_steps=12):
    require(type(max_steps)==int and 1<=max_steps<=50,'步骤限额须1—50')
    completed=[];seen=set()
    for _ in range(max_steps):
        # Local operations only; do not hold this lock across provider calls.
        with exclusive(root):
            ep=Episode(root,name);a=action(ep)
            if a['run_state']!='RUNNABLE':
                if any(j.get('state') == 'RUNNING' for j in ep.s.get('external_jobs', [])):
                    return {'completed':completed,'next':a,'run_state':a['run_state']}
                if a['action_type']=='writer-task':
                    try:
                        from .narration import writer_packet
                        a['task_packet']=writer_packet(ep)
                    except WorkflowError as exc:a['stop_reason']=str(exc)
                elif a['action_type']=='paragraph-evidence':
                    from .editorial import map_task
                    a['task_packet'] = map_task(ep)
                elif a['action_type']=='review-packet':
                    from .editorial import enabled, ANCHORS
                    if enabled(ep.s):
                        a['review_packets'] = {
                            role: ep.review_packet(role) for role in ANCHORS
                            if ep.s['reviews'].get(role, {}).get('input_hash') != ep.signature()
                            or ep.s['reviews'][role].get('conclusion') != 'PASS'}
                return {'completed':completed,'next':a,'run_state':a['run_state']}
            if a['action_id'] in seen:return {'completed':completed,'next':a,'run_state':'BLOCKED','stop_reason':'相同动作和输入未产生可验证推进'}
            seen.add(a['action_id'])
            ledger=ep.path/'00_项目记录/续跑动作.json';records=read(ledger) if ledger.exists() else {}
            prior=records.get(a['action_id'])
            if prior and prior['state']=='RUNNING':return {'completed':completed,'next':a,'run_state':'BLOCKED','stop_reason':'上次执行结果未知；先核对产物与回执再恢复，禁止重复领取'}
            if prior and prior['state']=='SUCCEEDED' and a['action_type']=='deliver':
                from pathlib import Path
                from .core import file_hash
                result=prior['result'];manifest=Path(result['directory'])/'生产资料清单.json'
                valid=manifest.is_file() and all((Path(result['directory'])/p).is_file() and file_hash(Path(result['directory'])/p)==sha for p,sha in read(manifest)['files'].items())
                if valid:return {'completed':completed,'run_state':'DONE','reused':True,'result':result,'next':'手动发布；播放数据另行录入'}
                return {'completed':completed,'run_state':'BLOCKED','stop_reason':'已交付文件缺失或哈希变化，先核对历史版本'}
            records[a['action_id']]={'action':a,'state':'RUNNING','at':now()};write(ledger,records)
            try:
                k=a['action_type']
                if k=='lock':result=ep.lock()
                elif k=='timing':
                    from .timing import measure_estimate
                    result = measure_estimate(ep)
                elif k=='minimax-package':
                    from .minimax import package
                    result=package(ep)
                elif k=='audio-arrived':
                    from .intake import audio_arrived
                    result=audio_arrived(ep)
                elif k=='audio-accept':
                    from .intake import accept_audio
                    result=accept_audio(ep)
                elif k=='deliver':result=ep.deliver()
                else:raise WorkflowError('没有实际执行器：'+k)
                if result.get('pending'):
                    records[a['action_id']].update(state='FAILED',result=result,error='本地交接存在未完成子步骤');write(ledger,records)
                    return {'completed':completed,'next':a,'run_state':'BLOCKED','stop_reason':'本地交接存在未完成子步骤','result':result}
                records[a['action_id']].update(state='SUCCEEDED',result=result);write(ledger,records)
                completed.append({'action':k,'result':result})
                if k=='deliver':return {'completed':completed,'run_state':'DONE','next':'手动发布；播放数据另行录入'}
            except (WorkflowError,OSError,ImportError) as exc:
                records[a['action_id']].update(state='FAILED',error=str(exc));write(ledger,records)
                return {'completed':completed,'next':a,'run_state':'BLOCKED','stop_reason':str(exc)}
    return {'completed':completed,'run_state':'BLOCKED','stop_reason':'本次步骤预算耗尽','resume_on':'run-until-blocked --episode '+name}
