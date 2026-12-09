"""Generation providers behind one small interface.

Real providers (called only when their key is set and mode is not 'demo'):
- fal.ai (FAL_KEY): images (Nano Banana 2, with character reference sheets for consistency),
  image-to-video (Kling 2.5 Turbo for motion shots, Kling 4.0 for hero shots) and Kling lip sync.
- ElevenLabs (ELEVENLABS_API_KEY): character voices (text-to-speech) and the music bed (Eleven Music).
Demo providers make placeholder frames, a synthetic pad and (on macOS) `say` voices, so a full episode
can be built, cut and previewed for free before any money is spent.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import shutil
import subprocess
import textwrap
import urllib.error
import urllib.request

from . import store

ELEVEN = 'https://api.elevenlabs.io'


class ProviderError(RuntimeError):
    pass


def ffmpeg(*args):
    return subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', *args], check=True,
                          capture_output=True)


def media_duration(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'json', str(path)],
                         check=True, capture_output=True, text=True).stdout
    return float(json.loads(out)['format']['duration'])


def download(url, dest):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=600) as response, dest.open('wb') as handle:
        shutil.copyfileobj(response, handle)
    return dest


def palette(seed):
    digest = hashlib.sha1(seed.encode()).digest()
    return tuple(60 + digest[i] % 160 for i in range(3))


# ---- demo -----------------------------------------------------------------

def demo_image(prompt, out_path, width=1920, height=1080, label='', characters=(), caption=''):
    """A storyboard-style placeholder frame: Abidjan skyline, lagoon, characters, and the shot prompt."""
    from PIL import Image, ImageDraw, ImageFont
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    lower = prompt.lower()
    night = any(w in lower for w in ('night', 'nuit', 'soir', 'evening', 'dark'))
    top, bottom = ((18, 22, 60), (80, 40, 90)) if night else ((255, 170, 90), (250, 225, 160))
    img = Image.new('RGB', (width, height))
    draw = ImageDraw.Draw(img)
    for y in range(height):
        t = y / height
        draw.line([(0, y), (width, y)], fill=tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    digest = hashlib.sha1(prompt.encode()).digest()
    x = 0
    i = 0
    while x < width:
        w = 60 + digest[i % len(digest)] % 120
        h = int(height * (0.18 + (digest[(i + 3) % len(digest)] % 40) / 100))
        shade = (30, 30, 55) if night else (70, 60, 80)
        draw.rectangle([x, int(height * 0.62) - h, x + w, int(height * 0.62)], fill=shade)
        if night:
            for wy in range(int(height * 0.62) - h + 12, int(height * 0.62) - 8, 26):
                for wx in range(x + 10, x + w - 10, 22):
                    if (wx + wy + i) % 3 == 0:
                        draw.rectangle([wx, wy, wx + 8, wy + 12], fill=(255, 210, 120))
        x += w + 8
        i += 1
    draw.rectangle([0, int(height * 0.62), width, height], fill=(20, 70, 110) if night else (40, 120, 160))
    for n, name in enumerate(characters[:4]):
        cx = int(width * (0.25 + 0.5 * n / max(1, len(characters[:4]) - 1 or 1))) if len(characters) > 1 else width // 2
        colour = palette(name)
        draw.ellipse([cx - 70, int(height * 0.40), cx + 70, int(height * 0.40) + 140], fill=colour)
        draw.rounded_rectangle([cx - 110, int(height * 0.40) + 150, cx + 110, int(height * 0.40) + 420], 50, fill=colour)
    try:
        font = ImageFont.truetype('DejaVuSans.ttf', 34)
        small = ImageFont.truetype('DejaVuSans.ttf', 26)
    except OSError:
        try:
            font = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 34)
            small = ImageFont.truetype('/System/Library/Fonts/Supplemental/Arial.ttf', 26)
        except OSError:
            font = small = ImageFont.load_default()
    lines = textwrap.wrap(caption or prompt, 90)[:2]
    box_top = int(height * 0.10)
    draw.rectangle([int(width * 0.06), box_top, int(width * 0.94), box_top + 30 + 44 * len(lines)], fill=(0, 0, 0))
    for n, line in enumerate(lines):
        draw.text((int(width * 0.06) + 30, box_top + 16 + n * 44), line, fill=(255, 255, 255), font=font)
    if label:
        x0 = int(width * 0.06)
        draw.rounded_rectangle([x0, box_top - 60, x0 + 16 * len(label) + 40, box_top - 8], 14, fill=(0, 0, 0))
        draw.text((x0 + 20, box_top - 50), label, fill=(255, 200, 80), font=small)
    img.save(out_path)
    return out_path


def demo_voice(text, out_path, voice_hint=''):
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if platform.system() == 'Darwin' and shutil.which('say'):
        voice = 'Amelie' if voice_hint == 'f' else 'Thomas'
        aiff = out_path.with_suffix('.aiff')
        try:
            subprocess.run(['say', '-v', voice, '-o', str(aiff), text], check=True, capture_output=True, timeout=120)
            ffmpeg('-i', str(aiff), '-ar', '48000', '-ac', '1', str(out_path))
            aiff.unlink(missing_ok=True)
            return out_path
        except (subprocess.SubprocessError, OSError):
            aiff.unlink(missing_ok=True)
    seconds = max(1.0, len(text.split()) / 2.6)
    # A soft murmur so timing can be checked; real voices replace it once ElevenLabs is set.
    ffmpeg('-f', 'lavfi', '-i', f'anoisesrc=c=pink:a=0.015:d={seconds:.2f}', '-af', 'lowpass=f=900',
           '-ar', '48000', '-ac', '1', str(out_path))
    return out_path


def demo_music(seconds, out_path):
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    expr = ('0.05*sin(2*PI*110*t)*(0.6+0.4*sin(2*PI*0.2*t))+0.04*sin(2*PI*164.81*t)'
            '+0.035*sin(2*PI*220*t)*(0.5+0.5*sin(2*PI*0.5*t))+0.03*sin(2*PI*277.18*t)')
    ffmpeg('-f', 'lavfi', '-i', f'aevalsrc={expr}:s=48000:d={seconds:.1f}', '-af',
           f'afade=t=in:d=2,afade=t=out:st={max(0, seconds - 3):.1f}:d=3', '-ac', '2', str(out_path))
    return out_path


# ---- fal.ai ---------------------------------------------------------------

def _fal():
    key = store.secret('FAL_KEY')
    if not key:
        raise ProviderError('FAL_KEY is not set')
    os.environ['FAL_KEY'] = key
    try:
        import fal_client
    except ImportError as exc:
        raise ProviderError('fal-client is not installed: run Install-Studio.command') from exc
    return fal_client


def fal_run(model, arguments):
    client = _fal()
    try:
        return client.subscribe(model, arguments=arguments, with_logs=False)
    except Exception as exc:  # the client raises plain exceptions with the API's message
        raise ProviderError(f'{model}: {str(exc)[:300]}') from exc


def fal_upload(path):
    return _fal().upload_file(str(path))


def fal_image(prompt, out_path, model, edit_model, refs=(), resolution='1K'):
    args = {'prompt': prompt, 'aspect_ratio': '16:9', 'num_images': 1, 'resolution': resolution, 'output_format': 'png'}
    refs = [r for r in refs if r and Path(r).exists()]
    if refs:
        args['image_urls'] = [fal_upload(r) for r in refs[:4]]
        result = fal_run(edit_model, args)
    else:
        result = fal_run(model, args)
    url = result['images'][0]['url']
    download(url, out_path)
    return url


def fal_video(image_path, prompt, seconds, model, image_url=''):
    image_url = image_url or fal_upload(image_path)
    if '/v4/' in model or model.startswith('kling/v4'):
        duration = int(min(30, max(3, math.ceil(seconds))))
        args = {'start_image_url': image_url, 'prompt': prompt, 'duration': duration, 'resolution': '1080p'}
    else:
        duration = 5 if seconds <= 5 else 10
        args = {'image_url': image_url, 'prompt': prompt, 'duration': str(duration)}
    result = fal_run(model, args)
    return result['video']['url'], duration


def fal_lipsync(video_url, audio_path, model):
    padded = Path(audio_path).with_name(Path(audio_path).stem + '-lipsync.mp3')
    ffmpeg('-i', str(audio_path), '-af', 'apad=whole_dur=2.2', '-ar', '44100', '-b:a', '128k', str(padded))
    result = fal_run(model, {'video_url': video_url, 'audio_url': fal_upload(padded)})
    return result['video']['url']


# ---- ElevenLabs -----------------------------------------------------------

def _eleven(path, body=None, method='POST', query=''):
    key = store.secret('ELEVENLABS_API_KEY')
    if not key:
        raise ProviderError('ELEVENLABS_API_KEY is not set')
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(ELEVEN + path + query, data=data, method=method,
                                     headers={'xi-api-key': key, 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=900) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        raise ProviderError(f'ElevenLabs {exc.code}: {exc.read()[:300].decode(errors="replace")}') from exc


def eleven_voices():
    return json.loads(_eleven('/v1/voices', method='GET')).get('voices', [])


def pick_voice(name, voices, taken=()):
    """Deterministic default voice for a character, preferring voices no one else uses."""
    pool = [v for v in voices if v['voice_id'] not in taken] or voices
    if not pool:
        raise ProviderError('No ElevenLabs voices available on this account')
    index = int(hashlib.sha1(name.encode()).hexdigest(), 16) % len(pool)
    return pool[index]['voice_id']


def eleven_tts(text, voice_id, out_path, model):
    audio = _eleven(f'/v1/text-to-speech/{voice_id}', {'text': text, 'model_id': model},
                    query='?output_format=mp3_44100_128')
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_bytes(audio)
    return out_path


def eleven_music(prompt, seconds, out_path, model):
    length = int(min(600000, max(10000, seconds * 1000)))
    audio = _eleven('/v1/music', {'prompt': prompt, 'music_length_ms': length, 'model_id': model,
                                  'force_instrumental': True}, query='?output_format=mp3_44100_128')
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_bytes(audio)
    return out_path


# ---- routing --------------------------------------------------------------

def live(capability, settings=None):
    """Which real provider serves a capability right now ('' means demo)."""
    settings = settings or store.settings()
    if settings.get('mode') == 'demo':
        return ''
    if capability in ('image', 'video', 'lipsync'):
        return 'fal' if store.secret('FAL_KEY') else ''
    if capability in ('voice', 'music'):
        return 'elevenlabs' if store.secret('ELEVENLABS_API_KEY') else ''
    if capability == 'writer':
        return 'claude' if store.secret('ANTHROPIC_API_KEY') else ''
    return ''
