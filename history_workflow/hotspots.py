"""Launch the separate hotspot module against this workbench's production root."""
import os
import subprocess
from pathlib import Path
from .core import require

def launch(root, arguments):
    module = Path(os.environ.get('HISTORY_HOTSPOT_MODULE', Path(__file__).resolve().parents[2] / '抖音热点抓取')).expanduser().resolve()
    python = module / '.venv/bin/python'
    require(python.is_file() and (module / 'hotspot/__main__.py').is_file(),
            '热点模块未安装；设置 HISTORY_HOTSPOT_MODULE 指向模块目录，并安装 requirements.txt')
    env = dict(os.environ)
    env['PYTHONPATH'] = str(module)
    return subprocess.call([str(python), '-m', 'hotspot', '--project', str(root), *(arguments or ['serve'])], cwd=module, env=env)
