"""Local web app (http://127.0.0.1:8765). Standard library only; binds to this Mac alone."""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import json
import mimetypes
from pathlib import Path
import re
import urllib.parse

from . import breakdown, jobs, produce, providers, store

WEB = Path(__file__).resolve().parent / 'web'
EDITABLE_EPISODE = ('title', 'script', 'description', 'music_prompt', 'publish_at', 'privacy', 'tags')
EDITABLE_SHOT = ('description', 'kind', 'camera', 'duration', 'dialogue', 'narration', 'characters', 'prompt_override')


def state():
    return {'settings': store.settings(), 'keys': store.secret_status(), 'series': store.list_series(),
            'jobs': jobs.status(), 'live': {c: providers.live(c) for c in ('writer', 'image', 'video', 'lipsync', 'voice', 'music')}}


def episode_view(sid, eid):
    series = store.get_series(sid)
    episode = store.get_episode(sid, eid)
    return {'series': series, 'episode': episode, 'estimate': produce.estimate(series, episode),
            'remaining': produce.estimate(series, episode, only_missing=True), 'job': jobs.status().get(eid)}


def update_shot(sid, eid, shid, changes):
    episode = store.get_episode(sid, eid)
    for _, shot in store.shots(episode):
        if shot['id'] == shid:
            for key in EDITABLE_SHOT:
                if key in changes:
                    shot[key] = changes[key]
            if shot['kind'] not in breakdown.KINDS or shot['camera'] not in breakdown.CAMERAS:
                raise ValueError('Unknown shot kind or camera move')
            shot['duration'] = breakdown.estimate_duration({**shot, 'duration': float(shot.get('duration') or 0)})
            shot['status'] = 'edited'
            store.save_episode(episode)
            return shot
    raise KeyError(f'Unknown shot {shid}')


class Handler(BaseHTTPRequestHandler):
    server_version = 'AnimeStudio/0.1'

    def log_message(self, fmt, *args):
        pass

    def send_json(self, value, code=200):
        body = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        length = int(self.headers.get('Content-Length') or 0)
        return json.loads(self.rfile.read(length) or b'{}') if length else {}

    def send_file(self, path):
        path = Path(path)
        if not path.is_file():
            return self.send_json({'error': 'Not found'}, 404)
        size = path.stat().st_size
        kind = mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
        start, end = 0, size - 1
        match = re.match(r'bytes=(\d*)-(\d*)', self.headers.get('Range', ''))
        if match and (match.group(1) or match.group(2)):
            if match.group(1):
                start = int(match.group(1))
                end = int(match.group(2)) if match.group(2) else end
            else:
                start = max(0, size - int(match.group(2)))
            end = min(end, size - 1)
            self.send_response(206)
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        else:
            self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(end - start + 1))
        self.send_header('Cache-Control', 'no-cache')
        self.end_headers()
        with path.open('rb') as handle:
            handle.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = handle.read(min(1 << 20, remaining))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    return
                remaining -= len(chunk)

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        parts = [urllib.parse.unquote(p) for p in url.path.strip('/').split('/') if p]
        try:
            if not parts:
                return self.send_file(WEB / 'index.html')
            if len(parts) == 1 and parts[0] in ('app.js', 'style.css'):
                return self.send_file(WEB / parts[0])
            if parts[:2] == ['api', 'state']:
                return self.send_json(state())
            if parts[0] == 'api' and len(parts) == 5 and parts[1] == 'series' and parts[3] == 'episodes':
                return self.send_json(episode_view(parts[2], parts[4]))
            if parts[0] == 'files' and len(parts) >= 3:
                base = store.series_dir(parts[1]).resolve()
                target = (base / '/'.join(parts[2:])).resolve()
                if base not in target.parents:
                    return self.send_json({'error': 'Not found'}, 404)
                return self.send_file(target)
            return self.send_json({'error': 'Not found'}, 404)
        except KeyError as exc:
            return self.send_json({'error': str(exc).strip("'")}, 404)

    def do_POST(self):
        parts = [urllib.parse.unquote(p) for p in urllib.parse.urlparse(self.path).path.strip('/').split('/') if p]
        if self.headers.get('Origin') and not re.match(r'^http://(127\.0\.0\.1|localhost)(:\d+)?$', self.headers['Origin']):
            return self.send_json({'error': 'Forbidden'}, 403)
        try:
            data = self.body()
            if parts == ['api', 'settings']:
                return self.send_json(store.save_settings(data))
            if parts == ['api', 'secrets']:
                store.save_secrets(data)
                return self.send_json(store.secret_status())
            if parts == ['api', 'demo']:
                from .__main__ import SAMPLE_SCRIPT
                series = next((s for s in store.list_series() if s['title'] == 'Babi Stories (démo)'), None) or \
                    store.create_series('Babi Stories (démo)', logline='La vie, les rêves et les galères de jeunes Abidjanais.')
                episode = store.create_episode(series['id'], 'Le grand jour', SAMPLE_SCRIPT)
                jobs.run(series['id'], episode['id'], 'make', {'minutes': 2})
                return self.send_json({'series': series['id'], 'episode': episode['id']})
            if parts == ['api', 'series']:
                return self.send_json(store.create_series(data.get('title', ''), data.get('style', ''), data.get('logline', ''),
                                                          data.get('language', 'fr')))
            if len(parts) >= 3 and parts[:2] == ['api', 'series']:
                sid, rest = parts[2], parts[3:]
                if not rest:
                    series = store.get_series(sid)
                    for key in ('title', 'logline', 'style', 'language'):
                        if key in data:
                            series[key] = data[key]
                    return self.send_json(store.save_series(series))
                if rest == ['characters']:
                    return self.send_json(store.upsert_character(sid, {k: data[k] for k in ('id', 'name', 'description', 'voice_id') if k in data}))
                if len(rest) == 3 and rest[0] == 'characters' and rest[2] == 'delete':
                    series = store.get_series(sid)
                    series['characters'] = [c for c in series['characters'] if c['id'] != rest[1]]
                    return self.send_json(store.save_series(series))
                if len(rest) == 3 and rest[0] == 'characters' and rest[2] == 'redraw':
                    series = store.get_series(sid)
                    for c in series['characters']:
                        if c['id'] == rest[1]:
                            c['ref_image'] = ''
                    return self.send_json(store.save_series(series))
                if rest == ['episodes']:
                    episode = store.create_episode(sid, data.get('title', ''), data.get('script', ''))
                    if data.get('action'):
                        jobs.run(sid, episode['id'], data['action'], data)
                    return self.send_json(episode)
                if len(rest) == 2 and rest[0] == 'episodes':
                    episode = store.get_episode(sid, rest[1])
                    for key in EDITABLE_EPISODE:
                        if key in data:
                            episode[key] = data[key]
                    return self.send_json(store.save_episode(episode))
                if len(rest) == 3 and rest[0] == 'episodes' and rest[2] == 'run':
                    return self.send_json(jobs.run(sid, rest[1], data.get('action', ''), data))
                if len(rest) == 4 and rest[0] == 'episodes' and rest[2] == 'shots':
                    return self.send_json(update_shot(sid, rest[1], rest[3], data))
            return self.send_json({'error': 'Not found'}, 404)
        except KeyError as exc:
            return self.send_json({'error': str(exc).strip("'")}, 404)
        except (ValueError, RuntimeError) as exc:
            return self.send_json({'error': str(exc)}, 400)


def serve(port=8765, host='127.0.0.1'):
    httpd = ThreadingHTTPServer((host, port), Handler)
    print(f'Anime Studio running at http://{host}:{port}', flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return httpd
