"""Stable user directories; state remains solely in the workspace."""
from pathlib import Path
from .core import inside, read, require, write

DIRECTORIES = (
    '00_制作说明', '01_故事文稿/口播定稿', '01_故事文稿/MiniMax配音稿',
    '02_音频素材/待导入', '02_音频素材/已接收原件', '02_音频素材/处理后音轨',
    '03_分镜图片/原图', '03_分镜图片/镜头与场景清单', '04_发布资料/标题与简介',
    '04_发布资料/封面/16比9', '04_发布资料/封面/4比3', '04_发布资料/封面/3比4',
    '04_发布资料/封面/9比16', '04_发布资料/封面/喜马拉雅', '04_发布资料/平台文案', '04_发布资料/收益资料',
    '05_剪辑资料/剪辑文档', '05_剪辑资料/字幕', '05_剪辑资料/工程说明',
    '06_视频成片/预览', '06_视频成片/正式', '07_文章资料/今日头条',
    '08_资料与创作说明', '90_历史版本')


def episode_directory(episode):
    settings = read(episode.root / '00_项目配置/工作台配置.json')
    require(settings.get('output_dir'), '先配置生产资料 output_dir，再补全桌面目录')
    output = Path(settings['output_dir']).expanduser().resolve()
    require(not output.is_relative_to(episode.root) and not episode.root.is_relative_to(output), '输出目录与运行目录不可嵌套')
    return inside(output, episode.s['episode'])


def ensure_episode_layout(episode):
    base = episode_directory(episode)
    created = []
    for name in DIRECTORIES:
        path = inside(base, name)
        if not path.exists():
            path.mkdir(parents=True, exist_ok=True)
            created.append(name)
        require(path.is_dir(), '生产目录被同名文件占用：' + name)
    note = base / '00_制作说明/目录说明.txt'
    if not note.exists():
        write(note, '这是稳定生产资料目录，不是程序状态。音频放入 02_音频素材/待导入。\n旧 r 版和 MiniMax_v 版只作历史保留。空目录不代表完成，音频验收后才制作图片与封面。\n')
    return {'directory': str(base), 'inbox': str(base / '02_音频素材/待导入'), 'created': created}
