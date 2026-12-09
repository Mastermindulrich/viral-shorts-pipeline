"""Automatic edit: shots -> timed clips -> one episode with voices, music bed, subtitles and a thumbnail.

No editor needed. Stills get a slow camera move, animated shots are fitted to their timing, each
scene fades in and out, the music ducks under dialogue, loudness is normalised for YouTube (-14 LUFS),
and an FCPXML timeline is written for anyone who still wants to open the cut in DaVinci Resolve.
"""
import html
import math
from pathlib import Path
import subprocess

from . import providers as pv
from . import store
from .produce import Producer, h

CARD_INTRO = 4.0
CARD_OUTRO = 5.0


def fonts(size):
    from PIL import ImageFont
    for name in ('/System/Library/Fonts/Supplemental/Arial Bold.ttf', '/System/Library/Fonts/Supplemental/Arial.ttf',
                 'DejaVuSans-Bold.ttf', 'DejaVuSans.ttf'):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def card(folder, name, lines, width, height, background=None):
    """Title card image, cached by its content so unchanged cards are never re-cut."""
    from PIL import Image, ImageDraw, ImageFilter
    path = Path(folder) / f'{name}-{h(lines, str(background), width, height)}.png'
    if path.exists():
        return path
    if background and Path(background).exists():
        img = Image.open(background).convert('RGB').resize((width, height)).filter(ImageFilter.GaussianBlur(8))
        img = Image.blend(img, Image.new('RGB', (width, height), (0, 0, 0)), 0.55)
    else:
        img = Image.new('RGB', (width, height), (12, 10, 24))
    draw = ImageDraw.Draw(img)
    sizes = [int(height * 0.09), int(height * 0.05), int(height * 0.035)]
    y = height * 0.36
    for n, text in enumerate(lines):
        font = fonts(sizes[min(n, 2)])
        box = draw.textbbox((0, 0), text, font=font)
        draw.text(((width - (box[2] - box[0])) / 2, y), text, font=font, fill=(255, 205, 90) if n == 0 else (255, 255, 255))
        y += (box[3] - box[1]) + height * 0.04
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return path


def thumbnail(path, image, title, number):
    from PIL import Image, ImageDraw
    base = Image.open(image).convert('RGB') if image and Path(image).exists() else Image.new('RGB', (1280, 720), (20, 20, 40))
    base = base.resize((1280, 720))
    draw = ImageDraw.Draw(base)
    font = fonts(78)
    small = fonts(40)
    words, lines, line = title.upper().split(), [], ''
    for word in words:
        trial = (line + ' ' + word).strip()
        if draw.textbbox((0, 0), trial, font=font)[2] > 1150 and line:
            lines.append(line)
            line = word
        else:
            line = trial
    lines.append(line)
    lines = lines[:3]
    y = 720 - 60 - len(lines) * 92
    draw.rounded_rectangle([40, y - 70, 300, y - 14], 16, fill=(255, 196, 0))
    draw.text((58, y - 66), f'ÉPISODE {number}', font=small, fill=(0, 0, 0))
    for text in lines:
        draw.text((44, y), text, font=font, fill=(255, 255, 255), stroke_width=6, stroke_fill=(0, 0, 0))
        y += 92
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    base.save(path, quality=90)
    return path


def kenburns(camera, frames):
    n = max(1, frames - 1)
    centre_x, centre_y = 'iw/2-(iw/zoom/2)', 'ih/2-(ih/zoom/2)'
    return {
        'push_in': (f'1+0.12*on/{n}', centre_x, centre_y),
        'pull_out': (f'1.12-0.12*on/{n}', centre_x, centre_y),
        'pan_right': ('1.12', f'(iw-iw/zoom)*on/{n}', centre_y),
        'pan_left': ('1.12', f'(iw-iw/zoom)*(1-on/{n})', centre_y),
        'tilt_up': ('1.12', centre_x, f'(ih-ih/zoom)*(1-on/{n})'),
        'tilt_down': ('1.12', centre_x, f'(ih-ih/zoom)*on/{n}'),
    }.get(camera, (f'1.03+0.03*on/{n}', centre_x, centre_y))


def has_libass():
    try:
        out = subprocess.run(['ffmpeg', '-hide_banner', '-filters'], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return False
    return ' subtitles ' in out


def srt_time(seconds):
    ms = int(round(seconds * 1000))
    return f'{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}'


class Editor:
    def __init__(self, series, episode, settings=None, progress=None):
        self.series, self.episode = series, episode
        self.settings = settings or store.settings()
        self.root = store.episode_dir(series['id'], episode['id'])
        self.render = self.root / 'render'
        self.W, self.H, self.fps = self.settings['width'], self.settings['height'], self.settings['fps']
        self.progress = progress or (lambda *a: None)
        self.producer = Producer(series, episode, self.settings)

    def visual(self, shot):
        assets = shot.get('assets', {})
        for key in ('lipsync', 'video'):
            if assets.get(key) and (self.root / assets[key]).exists():
                return 'video', self.root / assets[key]
        if assets.get('image') and (self.root / assets['image']).exists():
            return 'image', self.root / assets['image']
        return 'none', None

    def clip(self, shot, fade_in=False, fade_out=False, image=None):
        kind, source = ('image', Path(image)) if image else self.visual(shot)
        if kind == 'none':
            source = pv.demo_image(shot.get('description', '') or shot['id'], self.root / 'assets' / 'images' / f'{shot["id"]}-missing.png',
                                   self.W, self.H, label=f'{shot["id"]} · missing frame')
            kind = 'image'
        duration = float(shot['duration'])
        frames = max(1, int(round(duration * self.fps)))
        key = h(str(source), source.stat().st_mtime if source.exists() else 0, [(c['path'], c['start']) for c in shot.get('audio', [])],
                duration, shot.get('camera'), fade_in, fade_out, self.W, self.H, self.fps)
        out = self.render / 'shots' / f'{shot["id"]}-{key}.mp4'
        if out.exists():
            return out
        out.parent.mkdir(parents=True, exist_ok=True)
        audio = self.render / 'audio' / f'{shot["id"]}-mix.wav'
        audio.parent.mkdir(parents=True, exist_ok=True)
        self.producer.mix_dialogue(shot, audio)
        fades = ''
        if fade_in:
            fades += ',fade=t=in:st=0:d=0.4'
        if fade_out:
            fades += f',fade=t=out:st={max(0, duration - 0.4):.3f}:d=0.4'
        if kind == 'image':
            z, x, y = kenburns(shot.get('camera'), frames)
            vf = (f'scale={self.W * 2}:{self.H * 2}:force_original_aspect_ratio=increase,crop={self.W * 2}:{self.H * 2},'
                  f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={self.W}x{self.H}:fps={self.fps},setsar=1{fades},format=yuv420p")
            inputs = ['-loop', '1', '-i', str(source)]
        else:
            vf = (f'scale={self.W}:{self.H}:force_original_aspect_ratio=increase,crop={self.W}:{self.H},'
                  f'fps={self.fps},setsar=1{fades},format=yuv420p')
            inputs = ['-stream_loop', '-1', '-i', str(source)]
        pv.ffmpeg(*inputs, '-i', str(audio), '-filter_complex', f'[0:v]{vf}[v];[1:a]aresample=48000,aformat=channel_layouts=stereo[a]',
                  '-map', '[v]', '-map', '[a]', '-frames:v', str(frames), '-t', f'{duration:.3f}',
                  '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-r', str(self.fps),
                  '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-shortest', str(out))
        return out

    def timeline(self):
        """Ordered list of (shot-like dict, fade_in, fade_out, image override) including title cards."""
        number, title = self.episode.get('number', 1), self.episode.get('title', '')
        first_image = next((self.root / s['assets']['image'] for _, s in store.shots(self.episode)
                            if s.get('assets', {}).get('image') and (self.root / s['assets']['image']).exists()), None)
        intro = card(self.render / 'cards', 'intro', [self.series['title'], f'Épisode {number}', title], self.W, self.H, first_image)
        outro = card(self.render / 'cards', 'outro', ['Abonne-toi', f'{self.series["title"]} · la suite bientôt', ''], self.W, self.H, first_image)
        items = [({'id': 'card-intro', 'duration': CARD_INTRO, 'camera': 'push_in', 'audio': []}, True, True, intro)]
        for scene in self.episode.get('scenes', []):
            for n, shot in enumerate(scene['shots']):
                items.append((shot, n == 0, n == len(scene['shots']) - 1, None))
        items.append(({'id': 'card-outro', 'duration': CARD_OUTRO, 'camera': 'pull_out', 'audio': []}, True, True, outro))
        return items

    def subtitles(self, items):
        entries, at = [], 0.0
        for shot, *_ in items:
            for clip in shot.get('audio', []):
                start = at + clip['start']
                entries.append((start, start + clip['duration'], clip['text']))
            at += float(shot['duration'])
        lines = []
        for n, (start, end, text) in enumerate(entries, 1):
            lines += [str(n), f'{srt_time(start)} --> {srt_time(end)}', text, '']
        path = self.render / 'episode.srt'
        path.write_text('\n'.join(lines), encoding='utf-8')
        return path, entries

    def resolve_timeline(self, clips):
        """FCPXML 1.9 of the per-shot clips (plus music) for optional finishing in DaVinci Resolve."""
        fps = self.fps
        assets, spine, offset = [], [], 0
        for n, (path, shot) in enumerate(clips, 1):
            frames = int(round(float(shot['duration']) * fps))
            assets.append(f'<asset id="r{n + 10}" name="{html.escape(shot["id"])}" src="file://{html.escape(str(path.resolve()))}" '
                          f'start="0s" duration="{frames}/{fps}s" hasVideo="1" hasAudio="1" format="r1"/>')
            spine.append(f'<asset-clip ref="r{n + 10}" name="{html.escape(shot["id"])}" offset="{offset}/{fps}s" duration="{frames}/{fps}s"/>')
            offset += frames
        music = self.episode.get('music', {}).get('path')
        if music:
            assets.append(f'<asset id="r2" name="music" src="file://{html.escape(str((self.root / music).resolve()))}" start="0s" '
                          f'duration="{offset}/{fps}s" hasAudio="1"/>')
            spine[0] = spine[0].replace('/>', f'><asset-clip ref="r2" lane="-1" offset="0s" duration="{offset}/{fps}s" name="music"/></asset-clip>', 1)
        xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE fcpxml>\n<fcpxml version="1.9"><resources>'
               f'<format id="r1" frameDuration="1/{fps}s" width="{self.W}" height="{self.H}"/>' + ''.join(assets) +
               '</resources><library><event name="Anime Studio"><project name="' + html.escape(self.episode.get('title', 'Episode')) +
               f'"><sequence format="r1" duration="{offset}/{fps}s"><spine>' + ''.join(spine) +
               '</spine></sequence></project></event></library></fcpxml>\n')
        path = self.render / 'timeline.fcpxml'
        path.write_text(xml, encoding='utf-8')
        return path

    def run(self):
        items = self.timeline()
        clips = []
        for n, (shot, fade_in, fade_out, image) in enumerate(items, 1):
            self.progress('edit', n, len(items) + 2, f'Cutting {shot["id"]}')
            clips.append((self.clip(shot, fade_in, fade_out, image), shot))
        listing = self.render / 'concat.txt'
        listing.write_text(''.join(f"file '{p.resolve()}'\n" for p, _ in clips))
        joined = self.render / 'joined.mp4'
        pv.ffmpeg('-f', 'concat', '-safe', '0', '-i', str(listing), '-c', 'copy', str(joined))
        srt, entries = self.subtitles(items)
        self.progress('mix', len(items) + 1, len(items) + 2, 'Music, loudness and subtitles')
        out = self.render / 'episode.mp4'
        music = self.episode.get('music', {}).get('path')
        burn = self.settings.get('burn_subtitles') and entries and has_libass()
        style = "FontName=Arial,FontSize=20,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=2,Shadow=0,MarginV=36"
        vf = ['-vf', f"subtitles=episode.srt:force_style='{style}'", '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20'] if burn else ['-c:v', 'copy']
        if music and (self.root / music).exists():
            graph = ('[1:a]volume=0.22,aformat=channel_layouts=stereo,aresample=48000[m];'
                     '[0:a]aformat=channel_layouts=stereo,asplit=2[v1][v2];'
                     '[m][v2]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=400[duck];'
                     '[v1][duck]amix=inputs=2:normalize=0:duration=first,loudnorm=I=-14:TP=-1.5:LRA=11[a]')
            args = ['-i', str(joined), '-stream_loop', '-1', '-i', str((self.root / music).resolve()), '-filter_complex', graph,
                    '-map', '0:v', '-map', '[a]']
        else:
            args = ['-i', str(joined), '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11', '-map', '0:v', '-map', '0:a']
        subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', *args, *vf, '-c:a', 'aac', '-b:a', '192k',
                        '-ar', '48000', '-movflags', '+faststart', str(out)], check=True, capture_output=True, cwd=self.render)
        joined.unlink(missing_ok=True)
        hero = next((s for _, s in store.shots(self.episode) if s['kind'] == 'hero' and s.get('assets', {}).get('image')), None) \
            or next((s for _, s in store.shots(self.episode) if s.get('assets', {}).get('image')), None)
        thumb = thumbnail(self.render / 'thumbnail.jpg', self.root / hero['assets']['image'] if hero else None,
                          self.episode.get('title', ''), self.episode.get('number', 1))
        fcpxml = self.resolve_timeline(clips)
        self.episode['render'] = {'video': str(out.relative_to(self.root)), 'thumbnail': str(thumb.relative_to(self.root)),
                                  'subtitles': str(srt.relative_to(self.root)), 'resolve': str(fcpxml.relative_to(self.root)),
                                  'duration': round(pv.media_duration(out), 2), 'burned_subtitles': bool(burn),
                                  'rendered_at': store.now()}
        self.episode['status'] = 'rendered'
        store.save_episode(self.episode)
        return out
