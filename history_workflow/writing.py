"""Freeze the workspace rules per episode. Fresh installs and fallback share one template."""
import copy
from .core import TEMPLATE, read

RULES = '00_项目配置/文稿编写规则.json'
DEFAULTS = read(TEMPLATE / RULES)


def config(root):
    path = root / RULES
    return read(path) if path.exists() else copy.deepcopy(DEFAULTS)
