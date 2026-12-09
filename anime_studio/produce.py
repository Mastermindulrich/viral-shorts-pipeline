"""Asset generation: character sheets, frames, voices, animation, lip sync and music.

Every asset is cached under a hash of what produced it (prompt, references, model, voice), so running
"Produce" again after editing one shot pays only for that shot. A budget guard stops before any paid
step that would take the episode past its budget.
"""
import hashlib
import json
import math
from pathlib import Path

from . import providers as pv
from . import store

LINE_GAP = 0.25
LEAD_IN = 0.3
TAIL = 0.5


def h(*parts):
    return hashlib.sha1(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]


# ---- prompts --------------------------------------------------------------

def character_prompt(series, character):
    return (f'Character reference sheet for an anime series: {character["name"]}. {character.get("description", "")}. '
            f'Full body front view and a head-and-shoulders close-up side by side, neutral light grey background, '
            f'no text. Art style: {series.get("style", "")}')


def shot_prompt(series, episode, scene, shot):
    cast = {c['name'].lower(): c for c in series.get('characters', [])}
    people = [cast[n.lower()] for n in shot.get('characters', []) if n.lower() in cast]
    who = ' '.join(f'{c["name"]}: {c.get("description", "")}.' for c in people if c.get('description'))
    setting = ', '.join(x for x in (scene.get('location'), scene.get('time_of_day')) if x)
    parts = [shot.get('description', ''), f'Setting: {setting}.' if setting else '', who,
             f'Art style: {series.get("style", "")}.', 'Cinematic 16:9 anime frame, no text, no subtitles, no watermark.']
    return ' '.join(p for p in parts if p).strip()


def motion_prompt(shot):
    moves = {'push_in': 'slow camera push in', 'pull_out': 'slow camera pull back', 'pan_left': 'gentle pan left',
             'pan_right': 'gentle pan right', 'tilt_up': 'slow tilt up', 'tilt_down': 'slow tilt down', 'static': 'locked-off camera'}
    talk = ' The speaking character talks naturally with subtle gestures.' if shot.get('dialogue') else ''
    return f'{shot.get("description", "")} {moves.get(shot.get("camera"), "")}. Anime style, smooth motion, consistent character.{talk}'


def character_refs(series, shot):
    cast = {c['name'].lower(): c for c in series.get('characters', [])}
    refs = []
    for name in shot.get('characters', []):
        c = cast.get(name.lower())
        if c and c.get('ref_image'):
            refs.append(str(store.series_dir(series['id']) / c['ref_image']))
    return refs


# ---- costs ----------------------------------------------------------------

def estimate(series, episode, settings=None, only_missing=False):
    """Estimated cost in USD of the paid steps, by category; demo steps cost nothing."""
    settings = settings or store.settings()
    price = settings['prices']
    live = {c: pv.live(c, settings) for c in ('image', 'video', 'lipsync', 'voice', 'music')}
    cost = {'images': 0.0, 'motion': 0.0, 'hero': 0.0, 'lipsync': 0.0, 'voices': 0.0, 'music': 0.0, 'characters': 0.0}
    total_seconds = 0.0
    for _, shot in store.shots(episode):
        assets = shot.get('assets', {})
        total_seconds += shot.get('duration', 0)
        if live['image'] and not (only_missing and assets.get('image_provider') == 'fal'):
            cost['images'] += price['image']
        if live['video'] and shot['kind'] == 'motion' and not (only_missing and assets.get('video')):
            cost['motion'] += price['motion_per_s'] * (5 if shot['duration'] <= 5 else 10)
        if live['video'] and shot['kind'] == 'hero' and not (only_missing and assets.get('video')):
            cost['hero'] += price['hero_per_s'] * min(30, max(3, math.ceil(shot['duration'])))
        if live['lipsync'] and shot['kind'] in ('motion', 'hero') and shot.get('dialogue') and not (only_missing and assets.get('lipsync')):
            cost['lipsync'] += price['lipsync_per_5s'] * max(1, math.ceil(min(10, shot['duration']) / 5))
        if live['voice'] and not (only_missing and assets.get('voice_provider') == 'elevenlabs'):
            chars = sum(len(l['text']) for l in shot.get('dialogue', [])) + len(shot.get('narration', ''))
            cost['voices'] += price['voice_per_1k_chars'] * chars / 1000
    if live['music'] and not (only_missing and (episode.get('music') or {}).get('provider') == 'elevenlabs'):
        cost['music'] += price['music_per_min'] * min(10, max(0.5, total_seconds / 60))
    if live['image']:
        missing = [c for c in series.get('characters', []) if not c.get('ref_image') or not only_missing]
        cost['characters'] += price['image'] * len(missing)
    cost = {k: round(v, 2) for k, v in cost.items()}
    return {'items': cost, 'total': round(sum(cost.values()), 2), 'live': live,
            'minutes': round(total_seconds / 60, 1)}


class BudgetExceeded(RuntimeError):
    pass


class Producer:
    def __init__(self, series, episode, settings=None, progress=None, allow_over_budget=False):
        self.series, self.episode = series, episode
        self.settings = settings or store.settings()
        self.root = store.episode_dir(series['id'], episode['id'])
        self.progress = progress or (lambda *a: None)
        self.allow_over_budget = allow_over_budget
        self.spend = episode.setdefault('spend', {'total': 0.0, 'items': []})

    def charge(self, what, usd):
        if usd <= 0:
            return
        budget = float(self.settings.get('budget_usd_per_episode') or 0)
        if budget and not self.allow_over_budget and self.spend['total'] + usd > budget:
            raise BudgetExceeded(f'Budget reached: ${self.spend["total"]:.2f} spent of ${budget:.2f}; '
                                 f'the next step ({what}) would cost about ${usd:.2f}. Raise the budget in Settings to continue.')
        self.spend['total'] = round(self.spend['total'] + usd, 4)
        self.spend['items'].append({'at': store.now(), 'what': what, 'usd': round(usd, 4)})

    # -- characters --
    def characters(self):
        changed = False
        for character in self.series.get('characters', []):
            ref = character.get('ref_image')
            if ref and (store.series_dir(self.series['id']) / ref).exists():
                continue
            rel = f'characters/{store.slug(character["name"], "character")}.png'
            out = store.series_dir(self.series['id']) / rel
            prompt = character_prompt(self.series, character)
            if pv.live('image', self.settings):
                self.charge(f'character sheet {character["name"]}', self.settings['prices']['image'])
                pv.fal_image(prompt, out, self.settings['image_model'], self.settings['image_edit_model'],
                             resolution=self.settings.get('image_resolution', '1K'))
                character['ref_provider'] = 'fal'
            else:
                pv.demo_image(prompt, out, 1024, 1024, label=character['name'], characters=[character['name']],
                              caption=character.get('description', '') or character['name'])
                character['ref_provider'] = 'demo'
            character['ref_image'] = rel
            changed = True
        if changed:
            store.save_series(self.series)

    # -- voices --
    def voice_for(self, name):
        if not name:
            return self.settings.get('narrator_voice_id', '')
        for c in self.series.get('characters', []):
            if c['name'].lower() == name.lower():
                return c.get('voice_id', '')
        return ''

    def ensure_voice_ids(self):
        """Give every speaking character (and the narrator) an ElevenLabs voice so nothing waits on the owner."""
        if not pv.live('voice', self.settings):
            return
        speakers = {l['character'] for _, s in store.shots(self.episode) for l in s.get('dialogue', [])}
        needs_narrator = any(s.get('narration') for _, s in store.shots(self.episode))
        missing = [c for c in self.series.get('characters', []) if c['name'] in speakers and not c.get('voice_id')]
        if not missing and not (needs_narrator and not self.settings.get('narrator_voice_id')):
            return
        voices = pv.eleven_voices()
        taken = {c.get('voice_id') for c in self.series.get('characters', []) if c.get('voice_id')}
        for c in missing:
            c['voice_id'] = pv.pick_voice(c['name'], voices, taken)
            taken.add(c['voice_id'])
        store.save_series(self.series)
        if needs_narrator and not self.settings.get('narrator_voice_id'):
            narrator = pv.pick_voice('Narrateur', voices, taken)
            self.settings = store.save_settings({'narrator_voice_id': narrator})

    def voices(self, shot):
        lines = [{'character': l['character'], 'text': l['text']} for l in shot.get('dialogue', [])]
        if shot.get('narration'):
            lines.insert(0, {'character': '', 'text': shot['narration']})
        clips, at = [], LEAD_IN
        provider = 'demo'
        for n, line in enumerate(lines):
            voice_id = self.voice_for(line['character'])
            use_live = pv.live('voice', self.settings) and voice_id
            key = h(line['text'], voice_id if use_live else 'demo', self.settings['tts_model'] if use_live else '')
            out = self.root / 'assets' / 'voice' / f'{shot["id"]}-{n}-{key}.{"mp3" if use_live else "wav"}'
            if not out.exists():
                if use_live:
                    self.charge(f'voice {shot["id"]}', self.settings['prices']['voice_per_1k_chars'] * len(line['text']) / 1000)
                    pv.eleven_tts(line['text'], voice_id, out, self.settings['tts_model'])
                else:
                    gender = 'f' if any(w in line['character'].lower() for w in ('awa', 'aya', 'fatou', 'mariam', 'aminata', 'adjoua')) else ''
                    pv.demo_voice(line['text'], out, gender)
            if use_live:
                provider = 'elevenlabs'
            seconds = pv.media_duration(out)
            clips.append({'path': str(out.relative_to(self.root)), 'start': round(at, 3), 'duration': round(seconds, 3),
                          'character': line['character'] or 'Narration', 'text': line['text']})
            at += seconds + LINE_GAP
        shot['audio'] = clips
        shot['assets']['voice_provider'] = provider if clips else ''
        if clips:
            shot['duration'] = round(max(shot['duration'], at - LINE_GAP + TAIL), 2)

    # -- frames and motion --
    def image(self, scene, shot):
        prompt = shot.get('prompt_override') or shot_prompt(self.series, self.episode, scene, shot)
        refs = character_refs(self.series, shot)
        use_live = bool(pv.live('image', self.settings))
        key = h(prompt, refs if use_live else [], self.settings['image_model'] if use_live else 'demo')
        out = self.root / 'assets' / 'images' / f'{shot["id"]}-{key}.png'
        if not out.exists():
            if use_live:
                self.charge(f'frame {shot["id"]}', self.settings['prices']['image'])
                shot['assets']['image_url'] = pv.fal_image(prompt, out, self.settings['image_model'],
                                                           self.settings['image_edit_model'], refs,
                                                           self.settings.get('image_resolution', '1K'))
            else:
                pv.demo_image(prompt, out, label=f'{shot["id"]} · {shot["kind"]} · demo', characters=shot.get('characters', []),
                              caption=shot.get('description', ''))
            shot['assets'].pop('video', None)
            shot['assets'].pop('lipsync', None)
        shot['assets']['image'] = str(out.relative_to(self.root))
        shot['assets']['image_provider'] = 'fal' if use_live else 'demo'
        shot['prompt'] = prompt

    def motion(self, shot):
        if shot['kind'] not in ('motion', 'hero') or not pv.live('video', self.settings):
            return
        model = self.settings['hero_model'] if shot['kind'] == 'hero' else self.settings['motion_model']
        prompt = motion_prompt(shot)
        key = h(shot['assets']['image'], prompt, model, math.ceil(shot['duration']))
        out = self.root / 'assets' / 'video' / f'{shot["id"]}-{key}.mp4'
        if not out.exists():
            seconds = shot['duration']
            billed = min(30, max(3, math.ceil(seconds))) if shot['kind'] == 'hero' else (5 if seconds <= 5 else 10)
            rate = self.settings['prices']['hero_per_s'] if shot['kind'] == 'hero' else self.settings['prices']['motion_per_s']
            self.charge(f'{shot["kind"]} video {shot["id"]}', rate * billed)
            url, _ = pv.fal_video(self.root / shot['assets']['image'], prompt, seconds, model,
                                  shot['assets'].get('image_url', ''))
            pv.download(url, out)
            shot['assets']['video_url'] = url
            shot['assets'].pop('lipsync', None)
        shot['assets']['video'] = str(out.relative_to(self.root))

    def lipsync(self, shot):
        speakers = {l['character'] for l in shot.get('dialogue', [])}
        if not shot['assets'].get('video') or not shot.get('dialogue') or len(speakers) != 1 or not pv.live('lipsync', self.settings):
            return
        voice = self.root / 'render' / 'audio' / f'{shot["id"]}-dialogue.wav'
        voice.parent.mkdir(parents=True, exist_ok=True)
        self.mix_dialogue(shot, voice, only_dialogue=True)
        key = h(shot['assets']['video'], [c['path'] for c in shot.get('audio', [])])
        out = self.root / 'assets' / 'lipsync' / f'{shot["id"]}-{key}.mp4'
        if not out.exists():
            self.charge(f'lip sync {shot["id"]}', self.settings['prices']['lipsync_per_5s'] * max(1, math.ceil(min(10, shot['duration']) / 5)))
            video_url = shot['assets'].get('video_url') or pv.fal_upload(self.root / shot['assets']['video'])
            pv.download(pv.fal_lipsync(video_url, voice, self.settings['lipsync_model']), out)
        shot['assets']['lipsync'] = str(out.relative_to(self.root))

    def mix_dialogue(self, shot, out, only_dialogue=False):
        """All of a shot's lines placed at their start times in one mono track of the shot's length."""
        clips = [c for c in shot.get('audio', []) if not (only_dialogue and c['character'] == 'Narration')]
        args, filters = [], []
        for n, clip in enumerate(clips):
            args += ['-i', str(self.root / clip['path'])]
            filters.append(f'[{n}:a]aresample=48000,aformat=channel_layouts=mono,adelay={int(clip["start"] * 1000)}[a{n}]')
        duration = shot['duration']
        if not clips:
            pv.ffmpeg('-f', 'lavfi', '-i', f'anullsrc=r=48000:cl=mono', '-t', f'{duration:.3f}', str(out))
            return out
        mix = ''.join(f'[a{n}]' for n in range(len(clips)))
        graph = ';'.join(filters) + f';{mix}amix=inputs={len(clips)}:normalize=0,apad,atrim=0:{duration:.3f}[out]'
        pv.ffmpeg(*args, '-filter_complex', graph, '-map', '[out]', '-ar', '48000', '-ac', '1', str(out))
        return out

    def music(self):
        seconds = sum(s['duration'] for _, s in store.shots(self.episode)) + 12
        prompt = self.episode.get('music_prompt') or 'Warm cinematic anime score with Ivorian coupé-décalé and afrobeat percussion, instrumental'
        use_live = bool(pv.live('music', self.settings))
        key = h(prompt, round(seconds / 30), self.settings['music_model'] if use_live else 'demo')
        out = self.root / 'assets' / 'music' / f'theme-{key}.{"mp3" if use_live else "wav"}'
        if not out.exists():
            if use_live:
                self.charge('music', self.settings['prices']['music_per_min'] * min(10, seconds / 60))
                pv.eleven_music(prompt, seconds, out, self.settings['music_model'])
            else:
                pv.demo_music(min(seconds, 900), out)
        self.episode['music'] = {'path': str(out.relative_to(self.root)), 'provider': 'elevenlabs' if use_live else 'demo',
                                 'prompt': prompt}

    def run(self, shot_ids=None):
        work = [(sc, s) for sc, s in store.shots(self.episode) if not shot_ids or s['id'] in shot_ids]
        total = len(work) + 2
        self.progress('characters', 0, total, 'Character sheets')
        self.characters()
        self.ensure_voice_ids()
        for n, (scene, shot) in enumerate(work, 1):
            shot.setdefault('assets', {})
            self.progress('shots', n, total, f'Shot {shot["id"]} ({shot["kind"]})')
            try:
                self.voices(shot)
                self.image(scene, shot)
                self.motion(shot)
                self.lipsync(shot)
                shot['status'] = 'ready'
                shot.pop('error', None)
            except BudgetExceeded:
                raise
            except Exception as exc:
                # One failed shot must not stop the episode: it falls back to its still frame.
                shot['status'] = 'fallback' if shot['assets'].get('image') else 'failed'
                shot['error'] = str(exc)[:300]
                store.log(self.episode, f'{shot["id"]}: {shot["error"]}')
            store.save_episode(self.episode)
        self.progress('music', total - 1, total, 'Music')
        self.music()
        store.save_episode(self.episode)
        return self.episode
