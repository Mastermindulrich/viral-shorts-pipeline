import datetime as dt
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from unittest import mock
import urllib.error
import urllib.request
import xml.dom.minidom

from anime_studio import assemble, breakdown, jobs, produce, providers, publish, server, store

FFMPEG = bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))

SCRIPT = """SCÈNE 1 – Yopougon, matin
Les gbakas klaxonnent. Koffi court vers l'arrêt.
KOFFI (essoufflé): Ah, c'est pas aujourd'hui je vais rater le gbaka !
AWA: Koffi, toujours en retard.
NARRATEUR: À Abidjan, chaque matin est une course.

SCÈNE 2 – Lagune, soir
AWA (douce): Demain on fait mieux.
"""


class StudioCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.patches = [mock.patch.object(store, 'STUDIO', self.tmp / 'studio'),
                        mock.patch.dict(os.environ, {'ANTHROPIC_API_KEY': '', 'FAL_KEY': '', 'ELEVENLABS_API_KEY': ''})]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)


class BreakdownTests(StudioCase):
    def test_script_becomes_scenes_shots_and_dialogue(self):
        scenes, characters, _ = breakdown.normalize(breakdown.parse_script(SCRIPT))
        self.assertEqual(len(scenes), 2)
        shots = [s for sc in scenes for s in sc['shots']]
        lines = [l for s in shots for l in s['dialogue']]
        self.assertEqual([l['character'] for l in lines], ['Koffi', 'Awa', 'Awa'])
        self.assertEqual(lines[0]['emotion'], 'essoufflé')
        self.assertTrue(any(s['narration'].startswith('À Abidjan') for s in shots))
        self.assertEqual({c['name'] for c in characters}, {'Koffi', 'Awa'})
        self.assertTrue(all(breakdown.MIN_SHOT <= s['duration'] <= breakdown.MAX_SHOT for s in shots))
        self.assertEqual(len({s['id'] for s in shots}), len(shots))

    def test_shot_mix_caps_hero_shots_and_keeps_enough_stills(self):
        raw = [{'description': f'Koffi runs and fights {i}!', 'kind': 'hero', 'camera': 'static', 'characters': [],
                'dialogue': [], 'narration': '', 'duration': 4} for i in range(20)]
        scenes, _, _ = breakdown.normalize({'scenes': [{'heading': 'x', 'shots': raw}]})
        kinds = [s['kind'] for s in scenes[0]['shots']]
        self.assertLessEqual(kinds.count('hero'), 3)
        self.assertGreaterEqual(kinds.count('still'), 8)

    def test_long_dialogue_is_split_into_several_shots(self):
        lines = [{'character': 'Koffi', 'text': ' '.join(['mot'] * 12), 'emotion': ''} for _ in range(5)]
        scenes, _, _ = breakdown.normalize({'scenes': [{'heading': 'x', 'shots': [
            {'description': 'talk', 'kind': 'motion', 'camera': 'static', 'characters': ['Koffi'], 'dialogue': lines,
             'narration': '', 'duration': 3}]}]})
        self.assertGreater(len(scenes[0]['shots']), 1)
        self.assertTrue(all(s['duration'] <= breakdown.MAX_SHOT for s in scenes[0]['shots']))

    def test_claude_writer_plan_fills_episode_and_adds_characters(self):
        plan = {'title': 'Le grand jour', 'logline': 'l', 'description': 'Une journée à Babi.', 'music_prompt': 'afrobeat',
                'tags': ['babi'], 'characters': [{'name': 'Koffi', 'description': 'young dancer, yellow shirt'}],
                'scenes': [{'heading': 'Plateau', 'location': 'Plateau', 'time_of_day': 'noon', 'summary': 's', 'music_mood': 'm',
                            'shots': [{'description': 'Koffi dances', 'camera': 'push_in', 'kind': 'hero', 'characters': ['Koffi'],
                                       'dialogue': [{'character': 'Koffi', 'text': 'On est ensemble !', 'emotion': 'joy'}],
                                       'narration': '', 'duration': 4}]}]}

        class Stream:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def get_final_message(self):
                return mock.Mock(stop_reason='end_turn', content=[mock.Mock(type='text', text=json.dumps(plan))])

        client = mock.Mock()
        client.messages.stream.return_value = Stream()
        series = store.create_series('Babi')
        episode = store.create_episode(series['id'], 'Episode 1', 'Koffi veut gagner le concours.')
        episode, added = breakdown.build(series, episode, 10, use_ai=True, client=client)
        kwargs = client.messages.stream.call_args.kwargs
        self.assertEqual(kwargs['output_config']['format']['type'], 'json_schema')
        self.assertEqual(kwargs['thinking'], {'type': 'adaptive'})
        self.assertEqual(episode['writer'], 'claude')
        self.assertEqual(episode['title'], 'Le grand jour')
        self.assertEqual(episode['description'], 'Une journée à Babi.')
        self.assertEqual([c['name'] for c in added], ['Koffi'])
        self.assertEqual(store.get_series(series['id'])['characters'][0]['description'], 'young dancer, yellow shirt')


class CostTests(StudioCase):
    def episode(self):
        series = store.create_series('Babi')
        episode = store.create_episode(series['id'], 'Ep', SCRIPT)
        episode, _ = breakdown.build(store.get_series(series['id']), episode, use_ai=False)
        return store.get_series(series['id']), episode

    def test_demo_mode_costs_nothing(self):
        series, episode = self.episode()
        self.assertEqual(produce.estimate(series, episode)['total'], 0)

    def test_live_estimate_prices_hero_and_motion_shots(self):
        series, episode = self.episode()
        with mock.patch.dict(os.environ, {'FAL_KEY': 'k', 'ELEVENLABS_API_KEY': 'k'}):
            estimate = produce.estimate(series, episode)
        self.assertGreater(estimate['items']['images'], 0)
        self.assertGreater(estimate['items']['motion'], 0)
        self.assertGreater(estimate['items']['music'], 0)
        self.assertLess(estimate['total'], 45)

    def test_budget_guard_stops_before_overspending(self):
        series, episode = self.episode()
        settings = {**store.settings(), 'budget_usd_per_episode': 1.0}
        producer = produce.Producer(series, episode, settings)
        producer.charge('frame', 0.6)
        with self.assertRaises(produce.BudgetExceeded):
            producer.charge('hero video', 0.8)
        self.assertEqual(episode['spend']['total'], 0.6)

    def test_speaking_characters_get_distinct_voices_automatically(self):
        series, episode = self.episode()
        voices = [{'voice_id': f'v{i}', 'name': f'V{i}'} for i in range(6)]
        with mock.patch.dict(os.environ, {'ELEVENLABS_API_KEY': 'k'}), mock.patch.object(providers, 'eleven_voices', return_value=voices):
            produce.Producer(series, episode).ensure_voice_ids()
        saved = store.get_series(series['id'])['characters']
        ids = [c['voice_id'] for c in saved]
        self.assertTrue(all(ids))
        self.assertEqual(len(set(ids)), len(ids))
        self.assertTrue(store.settings()['narrator_voice_id'])


@unittest.skipUnless(FFMPEG, 'FFmpeg is required for rendering')
class RenderTests(StudioCase):
    def test_demo_episode_renders_end_to_end(self):
        series = store.create_series('Babi')
        episode = store.create_episode(series['id'], 'Ep', SCRIPT)
        result = jobs.run(series['id'], episode['id'], 'make', {}, wait=True)
        self.assertEqual(result['state'], 'done', result.get('error'))
        episode = store.get_episode(series['id'], episode['id'])
        root = store.episode_dir(series['id'], episode['id'])
        video = root / episode['render']['video']
        self.assertTrue(video.exists())
        planned = sum(s['duration'] for _, s in store.shots(episode)) + assemble.CARD_INTRO + assemble.CARD_OUTRO
        self.assertAlmostEqual(episode['render']['duration'], planned, delta=1.0)
        srt = (root / episode['render']['subtitles']).read_text()
        self.assertIn("rater le gbaka", srt)
        xml.dom.minidom.parse(str(root / episode['render']['resolve']))
        self.assertTrue((root / episode['render']['thumbnail']).exists())
        self.assertEqual(episode['spend']['total'], 0)
        # A second render reuses every cut shot.
        before = sorted(p.name for p in (root / 'render' / 'shots').iterdir())
        assemble.Editor(store.get_series(series['id']), episode).run()
        self.assertEqual(before, sorted(p.name for p in (root / 'render' / 'shots').iterdir()))


class PublishTests(StudioCase):
    def setUp(self):
        super().setUp()
        self.series = store.create_series('Babi Stories')
        self.episode = store.create_episode(self.series['id'], 'Le grand jour', SCRIPT)
        self.episode['description'] = 'Koffi veut gagner.'

    def test_metadata_is_french_film_category_and_scheduling_forces_private(self):
        settings = store.settings()
        body = publish.metadata(self.series, self.episode, settings)
        self.assertEqual(body['snippet']['title'], 'Babi Stories – Épisode 1 : Le grand jour')
        self.assertEqual(body['snippet']['categoryId'], '1')
        self.assertEqual(body['snippet']['defaultLanguage'], 'fr')
        self.assertNotIn('Source:', body['snippet']['description'])
        later = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)).isoformat()
        body = publish.metadata(self.series, {**self.episode, 'publish_at': later, 'privacy': 'public'}, settings)
        self.assertEqual(body['status']['privacyStatus'], 'private')
        self.assertTrue(body['status']['publishAt'].endswith('Z'))
        with self.assertRaises(ValueError):
            publish.metadata(self.series, {**self.episode, 'publish_at': '2020-01-01T00:00:00+00:00'}, settings)

    def test_upload_verifies_channel_writes_receipt_and_refuses_a_second_send(self):
        try:
            import googleapiclient  # noqa: F401
        except ImportError:
            self.skipTest('google-api-python-client not installed')
        root = store.episode_dir(self.series['id'], self.episode['id'])
        (root / 'render').mkdir(parents=True)
        (root / 'render' / 'episode.mp4').write_bytes(b'0' * 1024)
        (root / 'render' / 'thumbnail.jpg').write_bytes(b'0' * 64)
        self.episode['render'] = {'video': 'render/episode.mp4', 'thumbnail': 'render/thumbnail.jpg'}
        service = mock.Mock()
        service.channels().list().execute.return_value = {'items': [{'id': 'UCX', 'snippet': {'title': 'Chan'}}]}
        service.videos().insert.return_value.next_chunk.return_value = (None, {'id': 'vid123'})
        settings = store.settings()
        settings['youtube']['expected_channel_id'] = 'UCX'
        result = publish.upload(self.series, self.episode, settings, service=service)
        self.assertEqual(result['video_id'], 'vid123')
        self.assertEqual(store.read(root / 'render' / 'upload.json')['state'], 'uploaded')
        service.thumbnails().set.assert_called()
        self.assertEqual(store.get_episode(self.series['id'], self.episode['id'])['status'], 'published')
        with self.assertRaises(ValueError):
            publish.upload(self.series, self.episode, settings, service=service)

    def test_upload_to_wrong_channel_is_blocked_before_any_receipt(self):
        try:
            import googleapiclient  # noqa: F401
        except ImportError:
            self.skipTest('google-api-python-client not installed')
        root = store.episode_dir(self.series['id'], self.episode['id'])
        (root / 'render').mkdir(parents=True)
        (root / 'render' / 'episode.mp4').write_bytes(b'0')
        self.episode['render'] = {'video': 'render/episode.mp4'}
        service = mock.Mock()
        service.channels().list().execute.return_value = {'items': [{'id': 'UCother', 'snippet': {'title': 'Other'}}]}
        settings = store.settings()
        settings['youtube']['expected_channel_id'] = 'UCX'
        with self.assertRaises(ValueError):
            publish.upload(self.series, self.episode, settings, service=service)
        self.assertFalse((root / 'render' / 'upload.json').exists())
        service.videos().insert.assert_not_called()


class AutoStartTests(unittest.TestCase):
    def test_studio_launch_agent_keeps_the_server_running_with_ffmpeg_on_path(self):
        import app_runtime
        config = app_runtime.studio_agent('/Users/x/vsp', '/Users/x')
        self.assertEqual(config['Label'], 'com.viralmomentclips.studio')
        self.assertEqual(config['ProgramArguments'], ['/Users/x/vsp/.venv/bin/python', '-m', 'anime_studio', 'serve', '--no-browser'])
        self.assertTrue(config['RunAtLoad'] and config['KeepAlive'])
        self.assertIn('/opt/homebrew/bin', config['EnvironmentVariables']['PATH'])
        self.assertEqual(config['WorkingDirectory'], '/Users/x/vsp')


class ServerTests(StudioCase):
    def setUp(self):
        super().setUp()
        self.httpd = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.base = f'http://127.0.0.1:{self.httpd.server_address[1]}'
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        super().tearDown()

    def call(self, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, headers={'Content-Type': 'application/json', **(headers or {})})
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read())

    def test_state_series_episode_and_shot_edit(self):
        self.assertIn('keys', self.call('/api/state'))
        series = self.call('/api/series', {'title': 'Babi'})
        episode = self.call(f'/api/series/{series["id"]}/episodes', {'title': 'Ep', 'script': SCRIPT})
        stored = store.get_episode(series['id'], episode['id'])
        stored, _ = breakdown.build(store.get_series(series['id']), stored, use_ai=False)
        store.save_episode(stored)
        shot = stored['scenes'][0]['shots'][1]
        edited = self.call(f'/api/series/{series["id"]}/episodes/{episode["id"]}/shots/{shot["id"]}', {'kind': 'hero', 'camera': 'pan_left'})
        self.assertEqual((edited['kind'], edited['camera'], edited['status']), ('hero', 'pan_left', 'edited'))
        view = self.call(f'/api/series/{series["id"]}/episodes/{episode["id"]}')
        self.assertIn('estimate', view)

    def test_files_cannot_escape_the_series_folder_and_foreign_pages_are_refused(self):
        series = self.call('/api/series', {'title': 'Babi'})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.call(f'/files/{series["id"]}/..%2F..%2Fsecrets.json')
        self.assertEqual(caught.exception.code, 404)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.call('/api/secrets', {'FAL_KEY': 'x'}, {'Origin': 'https://evil.example'})
        self.assertEqual(caught.exception.code, 403)
        self.assertFalse(store.secret_status()['FAL_KEY'])


if __name__ == '__main__':
    unittest.main()
