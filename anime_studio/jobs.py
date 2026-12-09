"""Background jobs: storyboard, produce, render, publish, or 'make' (all of them, one button)."""
import threading
import traceback

from . import assemble, breakdown, produce, publish, store

_jobs = {}
_lock = threading.Lock()

ACTIONS = ('storyboard', 'produce', 'render', 'publish', 'make')


def status():
    with _lock:
        return {k: dict(v) for k, v in _jobs.items()}


def busy(eid):
    with _lock:
        return _jobs.get(eid, {}).get('state') == 'running'


def _set(eid, **values):
    with _lock:
        _jobs.setdefault(eid, {}).update(values)


def run(sid, eid, action, options=None, wait=False):
    if action not in ACTIONS:
        raise ValueError(f'Unknown action {action}')
    if busy(eid):
        raise RuntimeError('This episode is already being worked on')
    options = options or {}
    _set(eid, state='running', action=action, stage='starting', done=0, total=1, message='Starting', error='', series=sid)
    thread = threading.Thread(target=_work, args=(sid, eid, action, options), daemon=True)
    thread.start()
    if wait:
        thread.join()
    return status()[eid]


def _work(sid, eid, action, options):
    def progress(stage, done, total, message):
        _set(eid, stage=stage, done=done, total=total, message=message)

    try:
        series = store.get_series(sid)
        episode = store.get_episode(sid, eid)
        settings = store.settings()
        steps = ['storyboard', 'produce', 'render'] if action == 'make' else [action]
        if action == 'make' and episode.get('scenes') and not options.get('rewrite'):
            steps.remove('storyboard')
        if action == 'make' and options.get('publish'):
            steps.append('publish')
        for step in steps:
            series = store.get_series(sid)
            if step == 'storyboard':
                progress('storyboard', 0, 1, 'Writing scenes and shots')
                episode, added = breakdown.build(series, episode, int(options.get('minutes') or 10), settings=settings)
                store.log(episode, f'Storyboard: {sum(1 for _ in store.shots(episode))} shots by {episode["writer"]}'
                          + (f', new characters {", ".join(c["name"] for c in added)}' if added else ''))
                store.save_episode(episode)
            elif step == 'produce':
                producer = produce.Producer(series, episode, settings, progress, bool(options.get('allow_over_budget')))
                producer.run(options.get('shots'))
                episode['status'] = 'produced'
                store.log(episode, f'Assets ready; spent ${episode["spend"]["total"]:.2f} so far')
                store.save_episode(episode)
            elif step == 'render':
                assemble.Editor(series, episode, settings, progress).run()
                store.log(episode, f'Rendered {episode["render"]["duration"]:.0f}s episode')
                store.save_episode(episode)
            elif step == 'publish':
                progress('publish', 0, 1, 'Uploading to YouTube')
                result = publish.upload(series, episode, settings)
                store.log(episode, f'YouTube: {result["url"]} ({result["privacy"]})')
                store.save_episode(episode)
            episode = store.get_episode(sid, eid)
        _set(eid, state='done', stage='done', message='Done', done=1, total=1)
    except Exception as exc:
        _set(eid, state='failed', error=str(exc)[:500], message='Stopped')
        try:
            episode = store.get_episode(sid, eid)
            store.log(episode, f'{action} stopped: {str(exc)[:300]}')
            store.save_episode(episode)
        except Exception:
            pass
        traceback.print_exc()
