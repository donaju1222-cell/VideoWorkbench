"""Portable media-tool defaults; valid explicit overrides are preserved."""
from pathlib import Path
import os


def bundled_setting(value, name, root):
    value = str(value)
    target = Path(root) / (name + '.exe')
    if value == name:
        return True
    if os.path.normcase(os.path.abspath(value)) == os.path.normcase(str(target.resolve())):
        return True
    old = Path(value)
    return (not old.is_file() and old.name.lower() == name + '.exe'
            and old.parent.name.lower() == 'tools'
            and old.parent.parent.name.lower().startswith('videoworkbench-'))


def resolve_media_tool(value, name, root):
    target = Path(root) / (name + '.exe')
    return str(target) if target.is_file() and bundled_setting(value, name, root) else value


def portable_settings(settings, root):
    result = dict(settings)
    for name in ('ffmpeg', 'ffprobe'):
        if bundled_setting(result[name], name, root):
            result[name] = name
    return result
