"""Projects (series), episodes and settings on disk, under data/studio/.

Layout:
  data/studio/settings.json                       studio settings (keys stay in secrets.json)
  data/studio/secrets.json                        API keys, mode 600, never committed
  data/studio/series/<sid>/series.json            style bible + characters
  data/studio/series/<sid>/characters/<cid>.png   character reference sheets
  data/studio/series/<sid>/episodes/<eid>/episode.json
  data/studio/series/<sid>/episodes/<eid>/assets/ generated images, videos, voices, music
  data/studio/series/<sid>/episodes/<eid>/render/ per-shot clips, final episode, thumbnail
"""
import datetime as dt
import json
import os
from pathlib import Path
import re
import secrets as _secrets
import threading

ROOT = Path(__file__).resolve().parent.parent
STUDIO = ROOT / 'data' / 'studio'

_lock = threading.RLock()

DEFAULT_SETTINGS = {
    'mode': 'auto',              # auto: real providers when keys exist, demo otherwise; demo: never spend
    'language': 'fr',
    'width': 1920, 'height': 1080, 'fps': 30,
    'burn_subtitles': True,
    'budget_usd_per_episode': 45.0,
    'shot_mix': {'hero': 0.15, 'motion': 0.45, 'still': 0.40},
    'writer_model': 'claude-opus-5-5',
    'image_model': 'fal-ai/nano-banana-2',
    'image_resolution': '1K',
    'image_edit_model': 'fal-ai/nano-banana-2/edit',
    'motion_model': 'fal-ai/kling-video/v2.5-turbo/standard/image-to-video',
    'hero_model': 'fal-ai/kling-video/v4/image-to-video',
    'lipsync_model': 'fal-ai/kling-video/lipsync/audio-to-video',
    'tts_model': 'eleven_multilingual_v2',
    'music_model': 'music_v1',
    'narrator_voice_id': '',
    # Estimated prices in USD; check each provider's pricing page and adjust here.
    'prices': {'image': 0.04, 'motion_per_s': 0.042, 'hero_per_s': 0.157, 'lipsync_per_5s': 0.07,
               'voice_per_1k_chars': 0.30, 'music_per_min': 0.80, 'writer': 0.15},
    'youtube': {'privacy': 'private', 'category_id': '1', 'default_language': 'fr',
                'made_for_kids': False, 'expected_channel_id': '', 'tags': ['anime', 'Abidjan', 'Côte d\'Ivoire']},
}

DEFAULT_STYLE = ('2D anime, cinematic cel shading, rich warm colours, detailed backgrounds of Abidjan '
                 '(Plateau towers, Cocody, Yopougon maquis, Treichville markets, gbaka minibuses, '
                 'the lagoon at golden hour), expressive faces, consistent character designs, 16:9 frame')


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')


def new_id(prefix):
    return prefix + '-' + _secrets.token_hex(4)


def slug(text, fallback='item'):
    value = re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')
    return value[:40] or fallback


def read(path, default=None):
    path = Path(path)
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return default


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False))
    tmp.replace(path)


def _merge(base, extra):
    out = dict(base)
    for key, value in (extra or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


def settings():
    saved = read(STUDIO / 'settings.json', {})
    merged = _merge(DEFAULT_SETTINGS, saved)
    if not merged['youtube'].get('expected_channel_id'):
        channel = (read(ROOT / 'config' / 'settings.json', {}) or {}).get('expected_channel_id', '')
        merged['youtube']['expected_channel_id'] = channel
    return merged


def save_settings(changes):
    with _lock:
        current = read(STUDIO / 'settings.json', {})
        changes = {k: v for k, v in (changes or {}).items() if k in DEFAULT_SETTINGS}
        write(STUDIO / 'settings.json', _merge(current, changes))
    return settings()


SECRET_NAMES = ('ANTHROPIC_API_KEY', 'FAL_KEY', 'ELEVENLABS_API_KEY')


def secret(name):
    value = os.environ.get(name, '').strip()
    if value:
        return value
    return (read(STUDIO / 'secrets.json', {}) or {}).get(name, '').strip()


def save_secrets(values):
    with _lock:
        path = STUDIO / 'secrets.json'
        current = read(path, {}) or {}
        for name in SECRET_NAMES:
            value = (values or {}).get(name)
            if value is None:
                continue
            value = value.strip()
            if value:
                current[name] = value
            else:
                current.pop(name, None)
        write(path, current)
        path.chmod(0o600)


def secret_status():
    return {name: bool(secret(name)) for name in SECRET_NAMES}


# ---- series ---------------------------------------------------------------

def series_dir(sid):
    return STUDIO / 'series' / sid


def list_series():
    root = STUDIO / 'series'
    items = []
    for path in sorted(root.glob('*/series.json')) if root.exists() else []:
        value = read(path)
        if value:
            value['episodes'] = [summary(e) for e in list_episodes(value['id'])]
            items.append(value)
    return items


def create_series(title, style='', logline='', language='fr'):
    sid = slug(title, 'series') + '-' + _secrets.token_hex(2)
    value = {'id': sid, 'title': title.strip() or 'Untitled series', 'logline': logline.strip(),
             'style': style.strip() or DEFAULT_STYLE, 'language': language, 'characters': [],
             'created_at': now()}
    write(series_dir(sid) / 'series.json', value)
    return value


def get_series(sid):
    value = read(series_dir(sid) / 'series.json')
    if not value:
        raise KeyError(f'Unknown series {sid}')
    return value


def save_series(value):
    with _lock:
        value['updated_at'] = now()
        write(series_dir(value['id']) / 'series.json', value)
    return value


def upsert_character(sid, character):
    with _lock:
        series = get_series(sid)
        cid = character.get('id') or slug(character.get('name', ''), 'character')
        character = {**{'id': cid, 'name': '', 'description': '', 'voice_id': '', 'ref_image': ''}, **character, 'id': cid}
        others = [c for c in series['characters'] if c['id'] != cid]
        series['characters'] = others + [character]
        save_series(series)
    return character


# ---- episodes -------------------------------------------------------------

def episode_dir(sid, eid):
    return series_dir(sid) / 'episodes' / eid


def list_episodes(sid):
    root = series_dir(sid) / 'episodes'
    items = [read(p) for p in sorted(root.glob('*/episode.json'))] if root.exists() else []
    return [e for e in items if e]


def create_episode(sid, title, script, number=None):
    get_series(sid)
    existing = list_episodes(sid)
    number = number or (max([e.get('number', 0) for e in existing] or [0]) + 1)
    eid = f'ep{number:02d}-' + _secrets.token_hex(2)
    value = {'id': eid, 'series_id': sid, 'number': number, 'title': title.strip() or f'Episode {number}',
             'script': script, 'status': 'draft', 'scenes': [], 'music_prompt': '', 'description': '',
             'tags': [], 'created_at': now(), 'log': []}
    write(episode_dir(sid, eid) / 'episode.json', value)
    return value


def get_episode(sid, eid):
    value = read(episode_dir(sid, eid) / 'episode.json')
    if not value:
        raise KeyError(f'Unknown episode {eid}')
    return value


def save_episode(value):
    with _lock:
        value['updated_at'] = now()
        write(episode_dir(value['series_id'], value['id']) / 'episode.json', value)
    return value


def log(episode, message):
    episode.setdefault('log', []).append({'at': now(), 'message': message})
    episode['log'] = episode['log'][-200:]


def shots(episode):
    for scene in episode.get('scenes', []):
        for shot in scene.get('shots', []):
            yield scene, shot


def summary(episode):
    all_shots = [s for _, s in shots(episode)]
    return {'id': episode['id'], 'number': episode.get('number'), 'title': episode.get('title'),
            'status': episode.get('status'), 'scenes': len(episode.get('scenes', [])), 'shots': len(all_shots),
            'duration': round(sum(s.get('duration', 0) for s in all_shots), 1),
            'video_id': (episode.get('upload') or {}).get('video_id', '')}
