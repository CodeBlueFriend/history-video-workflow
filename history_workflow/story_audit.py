"""Read-only editorial diagnostics for current and historical episode snapshots."""
from collections import defaultdict

from .core import SCORES


def _chapter_findings(s):
    chapters = (s.get('chapter_budget') or {}).get('chapters', [])
    for field, code, label in (
        ('transition', 'REPEATED_TRANSITION', '过桥'),
        ('new_information', 'REPEATED_NEW_INFORMATION', '新增信息'),
    ):
        groups = defaultdict(list)
        for index, chapter in enumerate(chapters, 1):
            value = chapter.get(field)
            if isinstance(value, str) and value.strip():
                groups[''.join(value.split()).rstrip('。！？!?')].append(str(chapter.get('id') or index))
        for value, locations in groups.items():
            if value and len(locations) > 1:
                yield dict(code=code, location='、'.join(locations),
                           detail=f'{len(locations)} 章的{label}相同「{value}」。请核对每章具体发生了什么变化。')


def _review_findings(s):
    groups = defaultdict(list)
    for role, review in (s.get('reviews') or {}).items():
        if role in ('evidence', 'outline'):
            continue
        scores = review.get('scores') or {}
        if not all(isinstance(scores.get(key), dict)
                   and type(scores[key].get('score')) in (int, float)
                   and isinstance(scores[key].get('reason'), str)
                   and scores[key]['reason'].strip() for key in SCORES):
            continue
        signature = tuple((scores[key]['score'], scores[key]['reason']) for key in SCORES)
        groups[signature].append(role)
    for roles in groups.values():
        if len(roles) > 1:
            yield dict(code='IDENTICAL_REVIEW_SCORES', location='、'.join(sorted(roles)),
                       detail='这些角色的六维分数与理由逐项相同。请核对各角色独立阅读的段落依据。')


def _mapping_findings(s):
    paragraphs = (s.get('script') or {}).get('paragraphs') or []
    if not paragraphs:
        return
    profile = s.get('narration_profile') or {}
    greeting = profile.get('greeting') or '各位朋友，大家好，欢迎来到长灯说史。'
    closing = ((s.get('writing_rules') or {}).get('closing') or {}).get('text')
    exempt = {p['id'] for i, p in enumerate(paragraphs)
              if (i > 0 and p['text'].strip() == greeting)
              or (i == len(paragraphs) - 1 and closing and p['text'].strip() == closing)}
    claims = s.get('claims') or {}
    reverse = {(pid, cid) for cid, claim in claims.items() for pid in claim.get('paragraphs') or []}
    mapping = s.get('paragraph_evidence')
    if not (mapping or {}).get('paragraphs'):
        # Before V8, claim cards were the only paragraph index. For missing
        # V8 tables, report coverage once instead of one warning per edge.
        covered = set() if profile else {pid for pid, _ in reverse} | exempt
    else:
        covered = set()
        forward = set()
        for row in mapping['paragraphs']:
            pid = row['id']
            sources = set(row.get('sources') or [])
            refs = row.get('claims') or []
            if row.get('nature') == 'GREETING_CLOSING':
                if pid not in exempt:
                    yield dict(code='MISUSED_GREETING_CLOSING', location=pid,
                               detail='这段不是独立问候或末段致谢，请核对段落性质并列明叙事依据。')
                covered.add(pid)
            elif refs and sources:
                covered.add(pid)
            for cid in refs:
                forward.add((pid, cid))
                if sources and not sources.intersection(claims.get(cid, {}).get('sources') or []):
                    yield dict(code='SOURCE_CLAIM_MISMATCH', location=pid,
                               detail=f'{cid} 所列来源与段落来源没有交集，请复核引据。')
        for pid, cid in sorted(forward ^ reverse):
            side = '段落表' if (pid, cid) in forward else '事实卡'
            yield dict(code='REVERSE_MAP_MISMATCH', location=pid,
                       detail=f'{pid} 与 {cid} 的关联仅见于{side}，请核对改稿后的双向对应。')
    missing = [p['id'] for p in paragraphs if p['id'] not in covered]
    if missing:
        yield dict(code='UNCOVERED_PARAGRAPH', location='、'.join(missing),
                   detail=f'{len(missing)} 段缺少完整的段落依据，请核对段落表或事实卡。')


def inspect_state(s) -> list[dict]:
    """Return advisory findings without changing the snapshot or invoking production steps."""
    return [*_chapter_findings(s), *_mapping_findings(s), *_review_findings(s)]
