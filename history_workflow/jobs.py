"""Durable external task ledger. Creating a job never claims execution."""
import uuid
from .core import digest, now, require
from .workflow import require_audio, writer_ready

VISUAL_TASKS = ('audio-anchors', 'body-images', 'covers', 'timed-plan', 'external-edit', 'player-assets')
TASK_TYPES = VISUAL_TASKS + ('writer', 'research', 'review', 'audio-alignment')


def inputs(episode, task_type):
    if task_type in VISUAL_TASKS:
        audio = require_audio(episode)
        return {'audio_acceptance': audio['input_hash'], 'title': digest(episode.s.get('publication') or episode.s['title']),
                'visual_policy': digest(episode.s.get('visual_policy')), 'cover_plan': digest(episode.s.get('cover_plan')),
                'edit_settings': digest(episode.s.get('editing_defaults')),
                'active_visual_mode': episode.s.get('active_visual_mode'),
                'player_variant': digest(episode.s.get('player_variant'))}
    if task_type == 'writer':
        writer_ready(episode)
        return {r: episode.stage_signature(r) for r in ('evidence', 'outline')}
    return {'content': episode.signature()}


def enqueue(episode, data):
    kind = data.get('task_type')
    require(kind in TASK_TYPES, '未知任务类型')
    require(data.get('actor') and data.get('tool'), '任务须指定实际执行者与工具')
    bound = inputs(episode, kind)
    jobs = episode.s.setdefault('external_jobs', [])
    operation = data.get('operation_id')
    for job in jobs:
        if operation and job['operation_id'] == operation:
            require(job['task_type'] == kind and job['input_hashes'] == bound, 'operation_id 已绑定其他输入；新版本须用新 operation_id')
            return {**job, 'reused': True}
        if not operation and not data.get('regenerate') and job['task_type'] == kind and job['input_hashes'] == bound:
            if job['state'] == 'PENDING' and job['tool'] == 'EXTERNAL_NOT_CONNECTED' and data['tool'] != 'EXTERNAL_NOT_CONNECTED':
                job.update(actor=data['actor'], tool=data['tool'])
                episode.save('绑定待执行任务工具 ' + job['job_id'])
            return {**job, 'reused': True}
    job = {'job_id': uuid.uuid4().hex, 'operation_id': operation or uuid.uuid4().hex,
           'episode_id': episode.s['episode'], 'task_type': kind, 'input_hashes': bound,
           'policy_versions': {'workflow': 6}, 'actor': data['actor'], 'tool': data['tool'],
           'state': 'PENDING', 'started_at': now(), 'completed_steps': [],
           'pending_steps': ['execute', 'register', 'review'], 'outputs': [], 'evidence': [],
           'errors': [], 'resume_action': '执行真实任务后 job-import；素材仍须 asset/verify-asset 正式采用'}
    jobs.append(job)
    episode.save('排队外部任务 ' + kind)
    return job


def register(episode, data):
    job = next((j for j in episode.s.get('external_jobs', []) if j['job_id'] == data.get('job_id')), None)
    require(job, '未知外部 job_id')
    require(data.get('input_hashes') == job['input_hashes'] == inputs(episode, job['task_type']), '外部回执输入已失效')
    require(data.get('actor') == job['actor'] and data.get('tool') == job['tool'], '回执执行者或工具不匹配')
    state = data.get('state')
    require(state in ('RUNNING', 'WAITING_USER', 'WAITING_EXTERNAL', 'PARTIAL', 'SUCCEEDED', 'FAILED'), '回执状态无效')
    for key in ('completed_steps', 'pending_steps', 'outputs', 'evidence', 'errors'):
        require(isinstance(data.get(key), list), '回执缺少数组 ' + key)
    require(not set(data['completed_steps']) & set(data['pending_steps']), '已完成和待做步骤冲突')
    require(set(job['completed_steps']) <= set(data['completed_steps']), '重试不得丢失已完成步骤')
    require(data.get('resume_action'), '缺少失败恢复/下一步动作')
    if state == 'SUCCEEDED':
        require(data['outputs'] and data['evidence'] and not data['pending_steps'] and not data['errors'], '完成回执须有真实产物证据且无待做/错误')
    for output in data['outputs']:
        require(output.get('path') and output.get('sha256'), '产物须为工作区相对路径及哈希；外部链接另列 evidence')
        episode.verify_file(output)
    job.setdefault('receipt_history', []).append({**data, 'received_at': now()})
    for key in ('state', 'completed_steps', 'pending_steps', 'outputs', 'evidence', 'errors', 'resume_action'):
        job[key] = data[key]
    episode.save('登记外部回执 ' + job['job_id'])
    return job


def visual_tasks(episode):
    require_audio(episode)
    from .player import order
    initial = order(episode.s)[:3]
    return {'jobs': [enqueue(episode, {'task_type': k, 'actor': 'Codex', 'tool': 'EXTERNAL_NOT_CONNECTED'})
                     for k in initial],
            'execution': 'PENDING', 'order': list(initial),
            'note': '这是串行任务清单；锚点必须按实际音轨核对，未生成图片或封面。'}


def start_job(episode, data):
    job = next((j for j in episode.s.get('external_jobs', []) if j['job_id'] == data.get('job_id')), None)
    require(job and job['input_hashes'] == inputs(episode, job['task_type']), '任务输入已失效或未知任务')
    require(job['tool'] != 'EXTERNAL_NOT_CONNECTED', '先以 job-create 绑定真实工具与执行者')
    if job['task_type'] == 'external-edit' and episode.s.get('efficiency_policy', {}).get('export_profile_required') is True:
        profile = episode.s.get('render_profile') or {}
        require(profile.get('input_hash') == episode.production_hash(), '开始外部剪辑前须冻结当前版本输出规格并验收短样片')
        episode.verify_file(profile['sample'])
    # RUNNING means execution has already been claimed. Treating a second
    # job-start as another claim can trigger duplicate paid work in the caller.
    require(job['state'] in ('PENDING', 'PARTIAL', 'FAILED'), '任务已在运行或当前状态不能开始；先登记回执，再按部分完成情况恢复')
    from .player import order as task_order
    order = task_order(episode.s)
    if job['task_type'] in VISUAL_TASKS:
        require(job['task_type'] in order, '当前版本不使用此视觉任务')
    if job['task_type'] in order:
        rank = order.index(job['task_type'])
        for kind in order[:rank]:
            completed = [j for j in episode.s['external_jobs'] if j['task_type'] == kind and j['input_hashes'] == inputs(episode, kind) and j['state'] == 'SUCCEEDED']
            require(completed, '串行前置任务未完成：' + kind)
            for output in completed[-1]['outputs']: episode.verify_file(output)
        require(not any(j['state'] == 'RUNNING' and j['job_id'] != job['job_id'] and j['task_type'] in order for j in episode.s['external_jobs']), '已有视觉任务运行，默认串行')
    job['state'] = 'RUNNING'
    episode.save('领取任务执行权 ' + job['job_id'])
    return job
