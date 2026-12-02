import re
import copy
import datetime as dt
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
import content_policy as policy
import pipeline as p
import scouting
import editorial
import test_editorial

BLOCKLIST=dict(mode='blocklist',allow=set(),block=set(),block_ids=set(),permitted=set(),permitted_ids=set())


class ContentPolicyTests(unittest.TestCase):
    # These rules (music, language, rights holders, scenes) run under both copyright modes. They are
    # checked in blocklist mode so each test isolates its own rule; PermissionFirstTests covers the
    # licence requirement that permission_only mode (the default since 2026-12-02) adds on top.
    def setUp(self):
        self.mode=patch.object(policy,'copyright_settings',return_value=BLOCKLIST); self.mode.start()

    def tearDown(self): self.mode.stop()

    def test_music_release_excluded_but_reactions_trailers_dance_kept(self):
        examples=[
            ({'title':'Artist - New Song (Official Music Video)','source':'Artist'},False),
            ({'title':'New Song','source':'ArtistVEVO','categoryId':'10'},False),
            ({'title':'New Song','source':'Artist - Topic','categoryId':'10'},False),
            ({'title':'Artist - Song (Official Audio)','source':'Artist'},False),
            ({'title':'Artist - Song Official Music Video REACTION','source':'Reaction channel'},True),
            # Owner rule 2026-11-24: official cuts are skipped (copyright); reactions to them stay allowed.
            ({'title':'New Film Official Trailer','source':'Movie studio'},False),
            ({'title':'New Film Official Trailer REACTION','source':'Movie fans'},True),
            ({'title':'Avengers: Doomsday | Final Trailer | In Theaters December 18','source':'Movie reuploads'},False),
            ({'title':'Artist - Hot Interview','source':'Artist','categoryId':'10'},True),
            ({'title':'Artist dance challenge','source':'ArtistVEVO','categoryId':'10'},True),
            ({'title':'Amapiano dance challenge','source':'Dancers','categoryId':'10','defaultAudioLanguage':'zu'},True),
            ({'title':'Hot interview','defaultAudioLanguage':'fr'},False),
            ({'title':'Gamer interview','defaultAudioLanguage':'en-GB'},True),
            ({'title':'Artist - Dance Tonight (Official Music Video)','source':'Artist'},False)]
        for item,expected in examples:
            with self.subTest(item=item): self.assertEqual(policy.screen(item)['eligible'],expected)

    def test_copyright_guard_skips_rights_holders_but_keeps_other_peoples_footage(self):
        blocked=[dict(title='Best scene',source='HBO'),dict(title='Recap',source='Disney Plus'),
                 dict(title='Clip',channelTitle='Marvel Entertainment'),dict(title='Live',source='Fox News'),
                 dict(title='Highlights',source='Sky Sports Football'),dict(title='GTA VI Trailer 2',source='Rockstar Games'),
                 dict(title='Rocky - Final Fight Scene | Movieclips',source='Movieclips'),
                 dict(title='GTA 6 Official Trailer 2',source='Some Reuploader'),dict(title='Friends Full Episode',source='Fan')]
        allowed=[dict(title='HBO fan edit of the finale',source='HBO fan edits'),
                 dict(title='GTA 6 Official Trailer 2 Breakdown - things you missed',source='Gamer'),
                 dict(title='Streamer plays GTA 6 for the first time',source='Indie Gaming Clips'),
                 dict(title='Crowd goes wild as striker scores',source='Stadium fan cam')]
        for item in blocked:
            with self.subTest(item=item):
                decision=policy.screen(item)
                self.assertFalse(decision['eligible']); self.assertEqual(decision['kind'],'copyright')
        for item in allowed:
            with self.subTest(item=item): self.assertTrue(policy.screen(item)['eligible'])

    def test_movie_and_tv_scenes_are_blocked_even_from_fan_channels(self):
        blocked=[dict(title='Captain America: Civil War - Airport Battle Scene (4K)',source='Scene Hub'),
                 dict(title='Steve Rogers is worthy | Avengers Endgame',source='Marvel Fan Edits'),
                 dict(title='The Boys S04E08 Homelander ending',source='Clips Daily'),
                 dict(title='Iron Man 4K HD scenes',source='Cinema Vault'),
                 dict(title='Interstellar (2014) - docking scene',source='Movie Moments'),
                 dict(title='Funny moment',source='Some channel',categoryId='1'),
                 dict(title='Best moment ever',source='Uploader',description='I do not own this video. All rights go to Disney.'),
                 dict(title='Opening scene that changed TV',source='TV Gold')]
        allowed=[dict(title='Police arrive at the crime scene in Texas',source='Local eyewitness'),
                 dict(title='Avengers Endgame theater reaction - crowd goes wild',source='Fan cam'),
                 dict(title='Marvel star arrested after airport fight',source='News today'),
                 dict(title='Captain America trailer breakdown - things you missed',source='Nerd Talk'),
                 dict(title='Behind the scenes at the Met Gala red carpet',source='Celebrity cam'),
                 dict(title='Streamer plays GTA 6 for the first time',source='Indie Gaming Clips',categoryId='20')]
        for item in blocked:
            with self.subTest(item=item):
                decision=policy.screen(item)
                self.assertFalse(decision['eligible']); self.assertEqual(decision['kind'],'copyright')
        for item in allowed:
            with self.subTest(item=item): self.assertTrue(policy.screen(item)['eligible'],policy.screen(item))
        self.assertEqual(policy.category_id(['Film & Animation']),'1')
        self.assertEqual(policy.category_id(['Music','Entertainment']),'10')
        self.assertEqual(policy.category_id(['Gaming']),'')

    def test_copyright_overrides_from_config(self):
        with patch.object(policy,'copyright_settings',return_value=dict(BLOCKLIST,allow={'hbo'},block={'my rival channel'})):
            self.assertEqual(policy.copyright_risk(dict(source='HBO',title='x')),'')
            self.assertTrue(policy.copyright_risk(dict(source='My Rival Channel',title='x')))

    def test_strict_music_screen_catches_unlabelled_and_nonofficial_releases(self):
        for item in [dict(title='A new single',source='Unknown label',categoryId='10'),
                     dict(title='Singer - Track M/V',source='Label'),
                     dict(title='Track (Visualizer)',source='Fan channel'),
                     dict(title='Singer - Reaction (Official Video)',categoryId='10'),
                     dict(title='Amapiano summer mix',categoryId='10'),
                     dict(title='Artist - Dance Tonight',categoryId='10'),
                     dict(title='Track',description='Provided to YouTube by Label')]:
            with self.subTest(item=item): self.assertFalse(policy.screen(item)['eligible'])
        for title in ['Song (Official Video) REACTION','First time hearing Song (Official Audio)',
                      'TikTok dance challenge','African urban dance battle','Singer interview']:
            with self.subTest(title=title):
                self.assertTrue(policy.screen(dict(title=title,categoryId='10'))['eligible'])

    def test_old_cache_hidden_until_metadata_checked_and_hidden_ids_persist(self):
        with tempfile.TemporaryDirectory() as td,patch.object(p,'DATA',Path(td)):
            old=dict(id='old',title='Unknown cached video')
            current=dict(id='current',title='Interview',policy_version=policy.VERSION,
                         published=dt.datetime.now(dt.timezone.utc).isoformat(),views=20000,
                         average_views_per_hour=1000,duration_seconds=600)
            self.assertEqual([x['id'] for x in scouting.visible_ranked([old,current])],['current'])
            scouting.hide_video(current)
            self.assertEqual(scouting.visible_ranked([current]),[])
            self.assertIn('current',p.read(p.DATA/'scouting-hidden.json'))
            scouting.restore_video('current')
            self.assertEqual(len(scouting.visible_ranked([current])),1)

    def test_hidden_video_is_not_requested_on_refresh(self):
        service=MagicMock()
        modules={'googleapiclient':types.ModuleType('googleapiclient'),'googleapiclient.discovery':types.SimpleNamespace(build=lambda *a,**k:service)}
        with tempfile.TemporaryDirectory() as td,patch.object(p,'DATA',Path(td)),patch.object(p,'credentials',return_value=None),patch.dict('sys.modules',modules):
            item=dict(id='hidden',title='Hidden release')
            p.write(p.DATA/'candidates.json',[item])
            scouting.hide_video(item)
            self.assertEqual(scouting.refresh(),[])
            service.videos.assert_not_called()

    def test_missing_language_is_not_claimed_english(self):
        self.assertEqual(policy.screen({'title':'Interview','defaultLanguage':'en'})['language_status'],'Language needs verification')

    def test_old_config_gets_topics_without_overwriting_custom_preferences(self):
        config={'searches_per_scan':2,'topics':[{'name':'Politics','query':'politics'}, {'name':'Music and concerts','query':'concert'}]}
        result=policy.discovery_config(config)
        self.assertEqual(result['searches_per_scan'],2)
        self.assertEqual(result['topics'][0],config['topics'][0])
        self.assertIn('African urban dance',[x['name'] for x in result['topics']])
        self.assertNotIn('Music and concerts',[x['name'] for x in result['topics']])
        self.assertEqual(policy.discovery_config(result),result)

    def test_saved_candidates_are_rescreened(self):
        # Owner rule 2026-11-24: trailers are studio footage even when re-uploaded; reactions stay.
        result=policy.visible_candidates([{'title':'Artist - Song (Official Video)'},{'title':'Movie trailer'},
                                          {'title':'Movie trailer reaction'}])
        self.assertEqual([x['title'] for x in result],['Movie trailer reaction'])

    def test_api_enrichment_filters_and_retains_exclusion_reason(self):
        service=MagicMock()
        snippet=dict(publishedAt='2026-10-23T00:00:00Z',channelTitle='Artist',categoryId='10')
        service.videos.return_value.list.return_value.execute.return_value={'items':[
            dict(id='music',snippet=dict(snippet,title='Artist - Song (Official Video)'),statistics={'viewCount':'999'},contentDetails={'duration':'PT3M'}),
            dict(id='reaction',snippet=dict(snippet,title='Song reaction',defaultAudioLanguage='en'),statistics={'viewCount':'100'},contentDetails={'duration':'PT8M'})]}
        modules={'googleapiclient':types.ModuleType('googleapiclient'),'googleapiclient.discovery':types.SimpleNamespace(build=lambda *a,**k:service)}
        with tempfile.TemporaryDirectory() as td,patch.object(p,'DATA',Path(td)),patch.object(p,'credentials',return_value=None),patch.dict('sys.modules',modules):
            p.write(p.DATA/'candidates.json',[dict(id=x,title=x,source='Creator',url='https://example.com/'+x) for x in ['music','reaction']])
            result=scouting.refresh()
            self.assertEqual([x['id'] for x in result],['reaction'])
            self.assertEqual(p.read(p.DATA/'scouting-exclusions.json')[0]['id'],'music')

class PermissionFirstTests(unittest.TestCase):
    """Owner 2026-12-02, after the first copyright strike (a clip of Tyrone Magnus's trailer reaction):
    only Creative Commons videos and permitted channels are clipped; strike filers and do-not-clip
    creators are skipped whatever the licence says."""
    CC='Creative Commons Attribution license (reuse allowed)'

    def settings(self, **values):
        return patch.object(policy,'copyright_settings',return_value=dict(BLOCKLIST,mode='permission_only',**values))

    def test_the_struck_video_and_its_creator_are_refused(self):
        struck=dict(title='Voltron - Official Teaser Trailer | Reaction!',source='Tyrone Magnus',channel_id='UCs95gwav7frv5HTVqAGa7uQ')
        with self.settings():
            for item in [struck,dict(struck,license=self.CC),dict(title='Anything',source='Tyrone Magnus Gaming',license=self.CC),
                         dict(title='Anything',source='Renamed',channel_id='UCs95gwav7frv5HTVqAGa7uQ',license=self.CC),
                         dict(title='Clip',source='Other',license=self.CC,description='Business: TyroneMagnusMedia@gmail.com')]:
                with self.subTest(item=item):
                    decision=policy.screen(item)
                    self.assertFalse(decision['eligible']); self.assertEqual(decision['kind'],'copyright')
                    self.assertIn('Tyrone Magnus',decision['reason'])
        # Even the older, looser mode refuses him now.
        with patch.object(policy,'copyright_settings',return_value=BLOCKLIST):
            self.assertIn('copyright strike',policy.copyright_risk(struck))

    def test_only_licensed_or_permitted_sources_pass(self):
        with self.settings(permitted={'friendly creator'},permitted_ids={'ucfriend'}):
            self.assertIn('No reuse permission',policy.copyright_risk(dict(title='Crowd goes wild as striker scores',source='Fan cam')))
            self.assertEqual(policy.copyright_risk(dict(title='Crowd goes wild as striker scores',source='Fan cam',license=self.CC)),'')
            self.assertEqual(policy.copyright_risk(dict(title='Crowd goes wild',source='Fan cam',license='creativeCommon')),'')
            self.assertIn('No reuse permission',policy.copyright_risk(dict(title='x',source='Fan cam',license='youtube')))
            self.assertEqual(policy.copyright_risk(dict(title='Podcast moment',source='Friendly Creator')),'')
            self.assertEqual(policy.copyright_risk(dict(title='Podcast moment',source='New name',channel_id='UCfriend')),'')
            self.assertTrue(policy.screen(dict(title='Street interview',source='Fan cam',license=self.CC,defaultAudioLanguage='en'))['eligible'])

    def test_licence_does_not_excuse_studio_footage_trailer_reactions_or_large_creators(self):
        with self.settings():
            for item in [dict(title='Clip',source='Marvel Entertainment'),dict(title='Breaking',source='MS NOW'),
                         dict(title='New Film Official Trailer REACTION',source='Movie fans'),
                         dict(title='Captain America trailer breakdown - things you missed',source='Nerd Talk'),
                         dict(title='Iron Man 4K HD scenes',source='Cinema Vault'),
                         dict(title='Best moment',source='Uploader',description='I do not own this video. All rights go to Disney.'),
                         dict(title='Kai Cenat plays GTA 6 for the first time',source='Gaming Clips'),
                         dict(title='The GTA 6 backlash',source='Asmongold TV  '),dict(title='x',source='Asmongold Clips'),
                         dict(title="Lebron James Tours Kai Cenat's House",source='Kai Cenat Live')]:
                with self.subTest(item=item): self.assertTrue(policy.copyright_risk(dict(item,license=self.CC)))
        # Written permission from a creator lifts the do-not-clip list, never the strike list.
        with self.settings(permitted={'asmongold clips','tyrone magnus'}):
            self.assertEqual(policy.copyright_risk(dict(title='x',source='Asmongold Clips')),'')
            self.assertTrue(policy.copyright_risk(dict(title='x',source='Tyrone Magnus')))

    def test_owner_block_list_beats_licence_and_permission(self):
        with self.settings(block={'rival'},block_ids={'ucrival'},permitted={'rival'}):
            self.assertIn('Blocked channel',policy.copyright_risk(dict(title='x',source='Rival',license=self.CC)))
            self.assertIn('Blocked channel',policy.copyright_risk(dict(title='x',source='Other',channel_id='UCrival',license=self.CC)))

    def test_shipped_config_is_permission_first_and_blocks_the_filer(self):
        cfg=policy.copyright_settings()
        self.assertEqual(cfg['mode'],'permission_only')
        self.assertIn('tyrone magnus',cfg['block']); self.assertIn('ucs95gwav7frv5htvqaga7uq',cfg['block_ids'])
        # A missing or broken config still means permission_only.
        with patch('pathlib.Path.read_text',side_effect=OSError):
            self.assertEqual(policy.copyright_settings()['mode'],'permission_only')

    def test_trailer_and_music_reaction_topics_are_retired(self):
        names=[x['name'] for x in policy.discovery_config({'topics':[{'name':'Movie trailers','query':'trailer reaction'}]})['topics']]
        for retired in ('Movie trailers','Music reactions','Movie scenes and fan cuts'): self.assertNotIn(retired,names)
        self.assertFalse(any(re.search(r'kai cenat|ishowspeed',x['query'],re.I) for x in policy.TOPICS))

    def test_audit_lists_posted_clips_the_rules_now_refuse(self):
        rows=[dict(video_id='eLerzwsqLhc',title='Voltron - Official Teaser Trailer | Reaction!',creator='Tyrone Magnus'),
              dict(video_id='ok',title='Street interview',creator='Fan cam',license=self.CC),
              dict(video_id='news',title='BREAKING: Senate vote',creator='MS NOW')]
        with self.settings():
            self.assertEqual([x['video_id'] for x in policy.source_audit(rows)],['eLerzwsqLhc','news'])


class DurationPolicyTests(unittest.TestCase):
    def test_sixty_is_accepted_sixty_plus_is_rejected(self):
        job=dict(id='test',start=100,end=160,title='Test',source_url='test',made_for_kids=False)
        p.validate(job)
        for duration in (180.001,240):
            with self.subTest(duration=duration),self.assertRaisesRegex(ValueError,'180'):
                p.validate(dict(job,end=100+duration))

    def test_real_media_duration_checked_not_only_job_metadata(self):
        for duration in (180.001,float('nan'),float('inf')):
            with patch.object(p,'probe',return_value={'format':{'duration':str(duration)}}),self.assertRaises(ValueError):
                p.validate_export_duration('unused')
        with patch.object(p,'probe',return_value={'format':{'duration':'180.0'}}): p.validate_export_duration('unused')

    def test_editor_rejects_long_and_non_english_scenes(self):
        fixture=test_editorial.EditorialTests(); fixture.setUp()
        segments=copy.deepcopy(fixture.segments); segments[-1]['end']=61
        long_segments=copy.deepcopy(segments)+[dict(start=40,end=181,text='Extra context')]
        with self.assertRaisesRegex(ValueError,'180'): editorial.validate_scene(dict(fixture.scene,last_segment=3),long_segments)
        with self.assertRaisesRegex(ValueError,'English'):
            editorial.validate_scene(dict(fixture.scene,spoken_language='fr'),fixture.segments)
