"""Validate recorded visual review evidence; never infer visual correctness."""
import hashlib
from .core import require

PROMPT_CHECKS = ('framing', 'anatomy', 'support_contact', 'occlusion', 'perspective', 'motion_caption_safety', 'historical_scope')
OUTPUT_CHECKS = ('anatomy', 'support_contact', 'occlusion', 'perspective', 'motion_caption_safety')

def validate(record, image_sha256):
    require(isinstance(record, dict), '缺少生图提示词与出图双阶段审核记录')
    prompt = record.get('prompt', '')
    require(prompt and record.get('prompt_sha256') == hashlib.sha256(prompt.encode()).hexdigest(), '提示词审核版本不匹配')
    require(record.get('image_sha256') == image_sha256, '出图审核未绑定当前图片')
    for stage, keys in (('prompt_review', PROMPT_CHECKS), ('output_review', OUTPUT_CHECKS)):
        review = record.get(stage) or {}
        require(review.get('reviewer') and review.get('reviewed_at') and review.get('result') == 'PASS', stage+'未完成实际审核')
        for key in keys:
            item = review.get('checks', {}).get(key, {})
            require(item.get('result') in ('PASS', 'NOT_APPLICABLE') and item.get('evidence'), stage+'缺少实际依据：'+key)
        require(not review.get('unresolved_issues'), stage+'仍有未解决问题')
    require(record['output_review'].get('actual_image_viewed') is True, '必须查看实际图片，不能按提示词自动批准出图')
    return record
