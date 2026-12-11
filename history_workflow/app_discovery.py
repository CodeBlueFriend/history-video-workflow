"""Bounded OpenCLI read-only discovery. No login, cookies, writes or inferred heat.

The CLI output is a lead until its time/metric semantics are independently
verified. Raw responses are shared with the radar archive.
"""
import json
import subprocess
from .core import digest

ROUTES = [
    ('douyin', 'board', ['douyin', 'hashtag', 'hot', '--limit', '50']),
    ('douyin', 'vertical', ['douyin', 'search', '科举', '--limit', '20']),
    ('weibo', 'board', ['weibo', 'hot']),
    ('weibo', 'vertical', ['weibo', 'search', '科举', '--limit', '20']),
]


def execute(arguments):
    proc = subprocess.run(['opencli', *arguments, '-f', 'json'], capture_output=True, text=True, timeout=15)
    return {'code': proc.returncode, 'stdout': proc.stdout, 'stderr': proc.stderr}


def discover(root, data, clock, runner=execute):
    from . import keyword_radar as radar
    outputs = []
    records = data.setdefault('app_discovery_runs', [])
    for platform, route, arguments in ROUTES:
        key = digest([platform, route, arguments])
        previous = next((x for x in reversed(records) if x['key']==key), None)
        minimum = 7200 if platform=='douyin' else 1800
        if previous and (clock()-radar.timestamp(previous['at'])).total_seconds() < minimum:
            outputs.append({**previous, 'cache': True, 'requested': False})
            continue
        result = {'key': key, 'platform': platform, 'route': route, 'at': clock().isoformat(),
                  'query': '科举' if route=='vertical' else None, 'arguments': arguments,
                  'surface': 'creator_web' if platform=='douyin' and route=='board' else 'web',
                  'requested': True, 'status': 'IN_PROGRESS', 'raw': None,
                  'query_budget': 3 if route=='vertical' else 1, 'used_queries': 1,
                  'note': '查询词不是热门推荐；网页不是App全量，个性化及时间口径待核'}
        records.append(result); radar.save(root, data)
        try:
            response = runner(arguments)
            result['raw'] = radar.archive(root, response)
            if response['code'] != 0:
                result.update(status='FAILED', reason='只读命令失败，见去敏原始回执')
            else:
                parsed = json.loads(response['stdout'])
                if not isinstance(parsed, list):
                    raise ValueError('CLI结构漂移：需要记录数组')
                result.update(status='LEADS_ONLY' if parsed else 'EMPTY_UNVERIFIED', returned_count=len(parsed),
                              reason='结果未完成来源时间及指标语义核验，不签发A/B资格')
        except Exception as exc:
            result.update(status='FAILED', reason=radar.redact(str(exc))[:400])
            if not result['raw']: result['absence_reason']='无可归档命令响应（超时/不可执行）'
        radar.save(root, data); outputs.append(result)
    return outputs
