"""Text -> scenes -> shots.

Two writers share one output shape:
- Claude (when ANTHROPIC_API_KEY is set): turns a premise into a full episode, or a finished
  script into a storyboard, with visual prompts, camera moves, dialogue and timing.
- An offline parser for screenplay-style text, so the studio works with no keys at all.

normalize() then gives every scene and shot an id, a duration and a production kind:
  still  = one image with a slow camera move (cheapest)
  motion = image animated by an image-to-video model (lip-synced when someone speaks)
  hero   = premium image-to-video for the key moments
"""
import json
import math
import re

from . import store

CAMERAS = ['static', 'push_in', 'pull_out', 'pan_left', 'pan_right', 'tilt_up', 'tilt_down']
KINDS = ['still', 'motion', 'hero']
WORDS_PER_SECOND = 2.6
MIN_SHOT, MAX_SHOT = 2.5, 12.0
ACTION_WORDS = re.compile(r"\b(cour[st]?|court|fuit|fuite|explos\w*|crie|hurle|frappe|tombe|saute|bagarre|poursuite|"
                          r"run\w*|chase\w*|fight\w*|explod\w*|crash\w*|scream\w*|jump\w*|falls?|punch\w*|race\w*|"
                          r"danse|dance\w*|pluie|storm|orage)\b", re.I)

SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'required': ['title', 'logline', 'description', 'music_prompt', 'tags', 'characters', 'scenes'],
    'properties': {
        'title': {'type': 'string'},
        'logline': {'type': 'string'},
        'description': {'type': 'string'},
        'music_prompt': {'type': 'string'},
        'tags': {'type': 'array', 'items': {'type': 'string'}},
        'characters': {'type': 'array', 'items': {
            'type': 'object', 'additionalProperties': False, 'required': ['name', 'description'],
            'properties': {'name': {'type': 'string'}, 'description': {'type': 'string'}}}},
        'scenes': {'type': 'array', 'items': {
            'type': 'object', 'additionalProperties': False,
            'required': ['heading', 'location', 'time_of_day', 'summary', 'music_mood', 'shots'],
            'properties': {
                'heading': {'type': 'string'}, 'location': {'type': 'string'},
                'time_of_day': {'type': 'string'}, 'summary': {'type': 'string'},
                'music_mood': {'type': 'string'},
                'shots': {'type': 'array', 'items': {
                    'type': 'object', 'additionalProperties': False,
                    'required': ['description', 'camera', 'kind', 'characters', 'dialogue', 'narration', 'duration'],
                    'properties': {
                        'description': {'type': 'string'},
                        'camera': {'type': 'string', 'enum': CAMERAS},
                        'kind': {'type': 'string', 'enum': KINDS},
                        'characters': {'type': 'array', 'items': {'type': 'string'}},
                        'dialogue': {'type': 'array', 'items': {
                            'type': 'object', 'additionalProperties': False,
                            'required': ['character', 'text', 'emotion'],
                            'properties': {'character': {'type': 'string'}, 'text': {'type': 'string'},
                                           'emotion': {'type': 'string'}}}},
                        'narration': {'type': 'string'},
                        'duration': {'type': 'number'}}}}}}},
    },
}

SYSTEM = """You are the showrunner, head writer and storyboard artist of an anime series. You turn text into a
production-ready shot list that an automated studio renders with AI image, video, voice and music models.

Rules:
- If the input is a premise or outline, write the full episode. If it is already a script, keep its story,
  dialogue and order, and only storyboard it.
- Target the requested runtime. A 10-minute episode is roughly 90 to 140 shots across 6 to 12 scenes.
- Dialogue and narration are in the series language. For an Abidjan series that means Ivorian French with
  natural Nouchi expressions where characters would use them, never caricature.
- `description` is an English image-generation prompt for one frame: who is in it, what they do, setting,
  lighting, composition and lens. Never name real people or brands. Do not repeat the art style; the studio
  adds it. Refer to characters by their exact names from `characters`.
- `kind`: about 40% `still` (establishing shots, reactions, quiet beats; a slow camera move is added),
  about 45% `motion` (people talking or moving), at most 15% `hero` (the key moments of the episode).
- `duration` in seconds: long enough for the shot's dialogue at a natural pace, 2.5 to 12.
- `characters` lists the names visible in the shot. `dialogue` lines belong to visible characters,
  `narration` is an off-screen voice-over (empty string when none).
- `music_mood` is a short English music prompt for the scene; `music_prompt` is the episode's main theme.
- `description` (episode level) is a YouTube description in the series language, 2 to 4 sentences.
"""


def estimate_duration(shot):
    words = sum(len(line.get('text', '').split()) for line in shot.get('dialogue', []))
    words += len((shot.get('narration') or '').split())
    lines = len(shot.get('dialogue', [])) + (1 if shot.get('narration') else 0)
    spoken = words / WORDS_PER_SECOND + 0.35 * lines + (0.8 if words else 0)
    return round(min(MAX_SHOT, max(MIN_SHOT, spoken, float(shot.get('duration') or 0))), 2)


def _cut_long(shot):
    """Split a shot whose dialogue would run past MAX_SHOT into several shots of the same frame."""
    lines = shot.get('dialogue', [])
    if estimate_duration({**shot, 'duration': 0}) < MAX_SHOT or len(lines) < 2:
        return [shot]
    parts, current = [], []
    for line in lines:
        trial = {**shot, 'dialogue': current + [line], 'narration': '', 'duration': 0}
        if current and estimate_duration(trial) >= MAX_SHOT:
            parts.append(current)
            current = [line]
        else:
            current.append(line)
    parts.append(current)
    out = []
    for i, part in enumerate(parts):
        out.append({**shot, 'dialogue': part, 'narration': shot.get('narration', '') if i == 0 else '',
                    'camera': shot.get('camera') if i == 0 else ('push_in' if i % 2 else 'static'), 'duration': 0})
    return out


def _significance(shot):
    text = shot.get('description', '') + ' ' + ' '.join(l.get('text', '') for l in shot.get('dialogue', []))
    score = 3 * len(ACTION_WORDS.findall(text)) + text.count('!')
    return score + (2 if shot.get('kind') == 'hero' else 0)


def balance_kinds(all_shots, mix):
    """Keep hero shots under their share and stills at or above theirs, the main lever on cost."""
    total = len(all_shots)
    if not total:
        return
    hero_cap = max(1, math.floor(total * mix.get('hero', 0.15))) if total >= 4 else 0
    heroes = [s for s in all_shots if s['kind'] == 'hero']
    if len(heroes) > hero_cap:
        for shot in sorted(heroes, key=_significance)[:len(heroes) - hero_cap]:
            shot['kind'] = 'motion'
    elif not heroes and hero_cap:
        candidates = sorted((s for s in all_shots if _significance(s) > 0), key=_significance, reverse=True)
        for shot in candidates[:hero_cap]:
            shot['kind'] = 'hero'
    still_floor = math.ceil(total * mix.get('still', 0.40))
    stills = sum(s['kind'] == 'still' for s in all_shots)
    if stills < still_floor:
        quiet = sorted((s for s in all_shots if s['kind'] == 'motion'),
                       key=lambda s: (bool(s.get('dialogue')), _significance(s)))
        for shot in quiet[:still_floor - stills]:
            shot['kind'] = 'still'


def normalize(plan, mix=None):
    """Give scenes and shots ids, kinds, cameras and durations; returns (scenes, characters, meta)."""
    mix = mix or store.DEFAULT_SETTINGS['shot_mix']
    scenes, flat = [], []
    for si, raw in enumerate(plan.get('scenes', []), 1):
        scene = {'id': f's{si:02d}', 'heading': raw.get('heading') or f'Scene {si}',
                 'location': raw.get('location', ''), 'time_of_day': raw.get('time_of_day', ''),
                 'summary': raw.get('summary', ''), 'music_mood': raw.get('music_mood', ''), 'shots': []}
        expanded = []
        for shot in raw.get('shots', []):
            expanded.extend(_cut_long(shot))
        for ti, raw_shot in enumerate(expanded, 1):
            camera = raw_shot.get('camera') if raw_shot.get('camera') in CAMERAS else ('push_in' if ti % 2 else 'pan_right')
            kind = raw_shot.get('kind') if raw_shot.get('kind') in KINDS else ('motion' if raw_shot.get('dialogue') else 'still')
            shot = {'id': f'{scene["id"]}-t{ti:02d}', 'description': raw_shot.get('description', '').strip(),
                    'camera': camera, 'kind': kind, 'characters': list(raw_shot.get('characters') or []),
                    'dialogue': [{'character': l.get('character', '').strip(), 'text': l.get('text', '').strip(),
                                  'emotion': l.get('emotion', '').strip()} for l in raw_shot.get('dialogue', []) if l.get('text', '').strip()],
                    'narration': (raw_shot.get('narration') or '').strip(), 'duration': 0, 'assets': {}, 'status': 'planned'}
            shot['duration'] = estimate_duration({**shot, 'duration': raw_shot.get('duration') or 0})
            scene['shots'].append(shot)
            flat.append(shot)
        if scene['shots']:
            scenes.append(scene)
    balance_kinds(flat, mix)
    names = {c['name'] for c in plan.get('characters', [])}
    for shot in flat:
        for line in shot['dialogue']:
            names.add(line['character'])
    characters = [c for c in plan.get('characters', []) if c.get('name')]
    known = {c['name'] for c in characters}
    characters += [{'name': n, 'description': ''} for n in sorted(names - known) if n]
    meta = {k: plan.get(k, '') for k in ('title', 'logline', 'description', 'music_prompt')}
    meta['tags'] = plan.get('tags', [])
    return scenes, characters, meta


# ---- offline parser -------------------------------------------------------

HEADING = re.compile(r'^\s*(#+\s*|(?:SC[EÈ]NE|SCENE|INT\.|EXT\.|INT/EXT\.?)\b)', re.I)
DIALOGUE = re.compile(r"^\s*([A-ZÀ-ÖØ-Ý][\wÀ-ÿ'\- ]{0,30}?)\s*(?:\(([^)]{1,40})\))?\s*:\s*(.+)$")
NARRATOR = {'NARRATEUR', 'NARRATRICE', 'NARRATOR', 'VOIX OFF', 'V.O.', 'VO'}


def parse_script(text):
    """Screenplay-ish text -> plan. Headings start scenes, NAME: lines are dialogue, other paragraphs action."""
    scenes, current = [], None

    def scene(heading):
        nonlocal current
        current = {'heading': heading, 'location': heading, 'time_of_day': '', 'summary': '',
                   'music_mood': '', 'shots': []}
        scenes.append(current)

    present = []
    for raw in re.split(r'\n', text or ''):
        line = raw.strip()
        if not line:
            continue
        if HEADING.match(line):
            heading = re.sub(r'^#+\s*', '', line).strip()
            scene(heading)
            present = []
            current['shots'].append({'description': f'Establishing shot: {heading}', 'camera': 'pan_right',
                                     'kind': 'still', 'characters': [], 'dialogue': [], 'narration': '', 'duration': 3.5})
            continue
        if current is None:
            scene('Ouverture')
        match = DIALOGUE.match(line)
        if match and len(match.group(1).split()) <= 3:
            name = match.group(1).strip()
            if name.upper() in NARRATOR:
                current['shots'].append({'description': current['shots'][-1]['description'] if current['shots'] else current['heading'],
                                         'camera': 'push_in', 'kind': 'still', 'characters': list(present),
                                         'dialogue': [], 'narration': match.group(3).strip()})
                continue
            name = name.title() if name.isupper() else name
            if name not in present:
                present.append(name)
            current['shots'].append({'description': f'{name} speaks, medium close-up, {current["heading"]}',
                                     'camera': 'static', 'kind': 'motion', 'characters': [name],
                                     'dialogue': [{'character': name, 'text': match.group(3).strip(),
                                                   'emotion': (match.group(2) or '').strip()}], 'narration': ''})
        else:
            kind = 'hero' if ACTION_WORDS.search(line) else 'still'
            current['shots'].append({'description': line, 'camera': 'push_in', 'kind': kind,
                                     'characters': list(present), 'dialogue': [], 'narration': '', 'duration': 4.0})
    return {'title': '', 'logline': '', 'description': '', 'music_prompt': '', 'tags': [],
            'characters': [], 'scenes': [s for s in scenes if s['shots']]}


# ---- Claude ---------------------------------------------------------------

def claude_plan(series, title, text, minutes=10, model='claude-opus-5-5', client=None):
    if client is None:
        import anthropic
        client = anthropic.Anthropic(api_key=store.secret('ANTHROPIC_API_KEY') or None)
    cast = '\n'.join(f'- {c["name"]}: {c.get("description", "")}' for c in series.get('characters', [])) or '(none yet)'
    prompt = (f'Series: {series.get("title")}\nLogline: {series.get("logline") or "-"}\n'
              f'Series language: {series.get("language", "fr")}\nKnown characters:\n{cast}\n\n'
              f'Episode title: {title or "(choose one)"}\nTarget runtime: about {minutes} minutes\n\n'
              f'<input>\n{text}\n</input>')
    with client.messages.stream(
            model=model, max_tokens=64000, system=SYSTEM,
            thinking={'type': 'adaptive'}, output_config={'effort': 'high', 'format': {'type': 'json_schema', 'schema': SCHEMA}},
            messages=[{'role': 'user', 'content': prompt}]) as stream:
        message = stream.get_final_message()
    if message.stop_reason == 'refusal':
        raise RuntimeError('The writer model declined this script. Rephrase the sensitive part and try again.')
    if message.stop_reason == 'max_tokens':
        raise RuntimeError('The episode was too long for one pass. Shorten the target runtime and try again.')
    text_out = next(b.text for b in message.content if b.type == 'text')
    return json.loads(text_out)


def build(series, episode, minutes=10, use_ai=None, settings=None, client=None):
    """Fill episode['scenes'] from episode['script']; adds new characters to the series."""
    settings = settings or store.settings()
    ai = use_ai if use_ai is not None else (settings['mode'] != 'demo' and bool(store.secret('ANTHROPIC_API_KEY')))
    plan = claude_plan(series, episode.get('title'), episode['script'], minutes, settings['writer_model'], client) if ai \
        else parse_script(episode['script'])
    scenes, characters, meta = normalize(plan, settings['shot_mix'])
    if not scenes:
        raise ValueError('No scenes found. Write a premise (with an AI key set) or a script with NAME: dialogue lines.')
    episode['scenes'] = scenes
    episode['writer'] = 'claude' if ai else 'offline-parser'
    for key in ('description', 'music_prompt', 'logline'):
        if meta.get(key) and not episode.get(key):
            episode[key] = meta[key]
    if meta.get('title') and episode.get('title', '').startswith('Episode '):
        episode['title'] = meta['title']
    episode['tags'] = episode.get('tags') or meta.get('tags', [])
    known = {c['name'].lower() for c in series.get('characters', [])}
    added = []
    for character in characters:
        if character['name'].lower() not in known:
            added.append(store.upsert_character(series['id'], {'name': character['name'],
                                                               'description': character.get('description', '')}))
    episode['status'] = 'storyboard'
    return episode, added
