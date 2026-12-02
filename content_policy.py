"""Channel preferences. Metadata screening is a heuristic, not artist verification."""
import re

VERSION='fresh-coherent-180s-v4'
# The former one-minute cap was removed. Keep a practical three-minute ceiling so
# clips remain short-form and rendering/upload costs remain bounded.
MAX_CLIP_SECONDS=180
# Sources must be finished, publicly downloadable videos short enough to process
# locally. Discovery and import share these limits so step 1 never offers a video
# that the download step will refuse.
MAX_SOURCE_SECONDS=20*60
MIN_SOURCE_SECONDS=30
# Owner focus (2026-11-22): GTA 6 is trending, so it keeps one search per scan and a
# small ranking boost. Later the same day the owner widened the channel back to viral
# moments across the spectrum (news, politics, geopolitics, celebrities, culture), so
# GTA no longer dominates; see scouting.trending_queries for the "what is buzzing today" source.
FOCUS={'name':'GTA 6 gameplay',
       'pattern':r'\bgta\s*-?\s*(6|vi)\b|\bgta6\b|grand\s+theft\s+auto\s*(6|vi)\b',
       'queries':['"GTA 6" gameplay funny moments','"GTA 6" gameplay first time playing reaction',
                  '"GTA 6" streamer gameplay crazy moment','"GTA 6" police chase gameplay',
                  '"GTA 6" gameplay commentary','"GTA 6" online gameplay chaos',
                  '"GTA 6" gameplay vice city exploring','"GTA 6" fails glitches gameplay']}

def is_focus(item):
    # Title and description only: a search hit is not GTA footage just because the query was.
    text=str(item.get('title',''))+' '+str(item.get('description',''))[:600]
    return bool(re.search(FOCUS['pattern'],text,re.I))

TOPICS=[
    {'name':'Champions League and football','query':'"Champions League" | Mbappe | Messi | Ronaldo reaction controversy goal fan footage'},
    {'name':'Viral sports moments','query':'NBA | basketball | football | tennis incredible moment controversy athlete reaction'},
    {'name':'Influencer life','query':'influencer creator drama surprise lifestyle viral moment'},
    {'name':'Streamer moments','query':'streamer viral moment funny reaction'},
    {'name':'Just happened','query':'breaking unexpected unbelievable caught on camera incident'},
    {'name':'Sports controversies','query':'athlete football player apology controversy interview reaction'},
    {'name':'Engineering hacks','query':'engineering hack invention clever mechanism demonstration'},
    {'name':'Celebrity viral footage','query':'celebrity red carpet beach fashion paparazzi viral moment'},
    {'name':'Gaming and streamers','query':'gaming streamer funny intense viral moments'},
    {'name':'Hot interviews','query':'heated revealing celebrity interview viral'},
    {'name':'African urban dance','query':'African urban dance amapiano afrobeats azonto dance'},
    {'name':'TikTok dance challenges','query':'TikTok viral dance challenge'},
    {'name':'Breaking news today','query':'breaking news today what happened reaction'},
    {'name':'Politics today','query':'politics news today speech debate moment'},
    {'name':'World news and geopolitics','query':'world news today geopolitics conflict announcement'},
    {'name':'Celebrity news','query':'celebrity news today viral moment interview'}]

# Retired topics. Music and gaming culture were replaced earlier; trailers, movie scenes and
# music reactions were dropped on 2026-12-02 after the channel's first copyright strike (a clip of a
# trailer reaction video): those searches only ever return footage someone else owns twice over.
RETIRED_TOPICS=('Music and concerts','Gaming and internet culture','Movie trailers','Movie scenes and fan cuts','Music reactions')

def discovery_config(config):
    """Overlay policy on old local configs, which the updater deliberately preserves."""
    result=dict(config)
    topics=[dict(x) for x in config.get('topics',[]) if x['name'] not in RETIRED_TOPICS]
    names={x['name'] for x in topics}
    topics.extend(dict(x) for x in TOPICS if x['name'] not in names)
    result['topics']=topics
    return result


def source_type(item):
    """Estimate only; channel names are not verified ownership badges."""
    channel=item.get('channelTitle',item.get('source',item.get('creator',''))).lower()
    if re.search(r'\bofficial\b|\b(espn|uefa|fifa|nba|nfl|sky sports|bbc|cnn|netflix)\b|vevo| - topic$',channel):
        return 'Likely official / publisher'
    return 'Unverified / possibly independent'

# Copyright guard (owner 2026-11-24): never clip uploads from the rights holders themselves
# (studios, TV networks, streaming services, record labels, game publishers, sports leagues and
# broadcasters, news networks) and never clip their official cuts (official trailers, official
# clips, full episodes), even when someone else re-uploads them, because Content ID claims those.
# Footage that other people filmed or posted (fans, eyewitnesses, streamers, commentators,
# reactions and breakdowns) stays allowed. Matching is on channel names and titles, an estimate.
RIGHTS_HOLDER_NAMES=[
    # Film studios and streaming services
    'hbo','hbo max','max','disney','disney plus','disney\\+','walt disney studios','marvel','marvel entertainment','marvel studios',
    'pixar','lucasfilm','star wars','dreamworks','dreamworks animation','warner bros','warner bros pictures','warner bros entertainment',
    'universal pictures','universal studios','illumination','sony pictures','sony pictures entertainment','columbia pictures',
    'paramount','paramount pictures','paramount plus','paramount\\+','lionsgate','lionsgate movies','a24','neon','focus features',
    '20th century studios','searchlight pictures','mgm','amazon mgm studios','prime video','amazon prime video','netflix',
    'netflix is a joke','apple tv','apple tv plus','apple tv\\+','hulu','peacock','crunchyroll','legendary','blumhouse','studiocanal',
    'movieclips','movieclips trailers','fandango','fandango movieclips','rotten tomatoes trailers','kinocheck','zero media',
    # TV networks and entertainment channels
    'nbc','abc','cbs','fox','fx','fx networks','amc','showtime','starz','bbc','bbc one','bbc three','itv','channel 4','sky',
    'comedy central','mtv','bet','e! entertainment','bravo','tlc','discovery','national geographic','nat geo','history',
    'cartoon network','adult swim','nickelodeon','the tonight show starring jimmy fallon','jimmy kimmel live','the late show with stephen colbert',
    'late night with seth meyers','the daily show','saturday night live','snl','the graham norton show','the ellen show',
    'the kelly clarkson show','good morning america','today','60 minutes','wwe','aew',
    # News networks
    'cnn','fox news','msnbc','nbc news','abc news','cbs news','cbs mornings','bbc news','sky news','al jazeera english',
    'reuters','associated press','the associated press','cnbc','bloomberg','bloomberg television','the guardian','the new york times',
    'the washington post','wall street journal','the wall street journal','pbs newshour','nbc nightly news','channel 4 news','itv news',
    'global news','cbc news','ms now','msnow','nbc news now','abc news live','livenow from fox','fox 5 dc',
    'forbes breaking news','the hill','c-span','sky news australia','wion','firstpost','the interview','times now','al jazeera','ctv news','france 24 english','dw news','times radio','gb news','newsmax','fox business',
    # Record labels and music companies
    'universal music group','umg','sony music','sony music entertainment','warner music','warner music group','atlantic records',
    'interscope','interscope records','def jam','def jam recordings','columbia records','rca records','capitol records',
    'republic records','island records','epic records','motown','big machine','hybe labels','smtown','jyp entertainment',
    'yg entertainment','mavin records','chocolate city','ymcmb','top dawg entertainment','ovo sound',
    # Game publishers (official trailers, reveals)
    'rockstar games','playstation','xbox','nintendo','nintendo of america','ea','electronic arts','ea sports','ubisoft',
    'activision','call of duty','blizzard entertainment','bethesda','square enix','capcom','bandai namco','sega','epic games',
    'fortnite','riot games','valve','2k','2k games','nba 2k','take-two interactive',
    # Sports leagues, clubs' rights holders and broadcasters
    'nba','nfl','mlb','nhl','mls','wnba','fifa','uefa','uefa champions league','premier league','laliga','la liga','bundesliga',
    'serie a','ligue 1','ufc','pga tour','atp tour','wta','formula 1','f1','nascar','olympics','espn','espn fc','espn uk',
    'sky sports','sky sports football','sky sports news','bt sport','tnt sports','tnt sports football','cbs sports','cbs sports golazo',
    'nbc sports','fox sports','dazn','dazn boxing','bein sports','sportsnet','tsn','house of highlights','bleacher report',
    'nfl films','nba on tnt','top rank boxing','matchroom boxing']
CHANNEL_SUFFIX=r'(?:\s+(?:official|channel|tv|uk|us|usa|ca|canada|india|australia|movies|trailers|on demand|news|hd|global|international|family|entertainment|studios|youtube))*'
RIGHTS_HOLDER=re.compile(r'^(?:the\s+)?(?:'+'|'.join(RIGHTS_HOLDER_NAMES)+r')'+CHANNEL_SUFFIX+r'$',re.I)
OFFICIAL_CUT=re.compile(r'\bofficial\s+(?:(?:final|teaser|international|uk|us|red band|launch|reveal|story|gameplay)\s+)?(?:trailer|teaser|clip|sneak peek|promo|featurette)\b|'
                        r'\bfull\s+episodes?\b|\bfull\s+movie\b|\bmovie\s*clip\b|\bscene\s*\(\d{4}\)|\|\s*movieclips\b',re.I)
COMMENTARY=re.compile(r'\b(react(?:s|ing|ion|ions)?|breakdown|explained|analysis|review|first time (?:watching|hearing|seeing)|things you missed|easter eggs|theory|theories|predictions?)\b',re.I)


# Movie and TV scenes (owner 2026-11-24): a scene re-uploaded by a fan channel is still the
# studio's footage and draws copyright claims, so it is skipped whoever posted it.
FILM_CATEGORIES={'1','30','43','44'}  # YouTube: Film & Animation, Movies, Shows, Trailers
SCENE=re.compile(r'\b(?:movie|film|tv|show|fight|final|opening|ending|deleted|best|iconic|funniest|funny|famous|emotional|'
                 r'epic|legendary|classic|cameo|death|battle|chase|post[- ]?credits?|mid[- ]?credits?)\s+scenes?\b|'
                 r'\bscenes?\s*(?:[|(\[]|[-–—:]\s|$)|\b(?:4k|hd|1080p|imax)\s+(?:scenes?|clips?|moments?)\b|'
                 r'\bmovie\s+(?:moments?|clips?|edit)\b|\bfilm\s+clips?\b|\bs\d{1,2}\s?e\d{1,2}\b|'
                 r'\bseason\s+\d+\s*,?\s*(?:ep(?:isode)?\.?\s*\d+)\b|\bpost[- ]?credits?\b|'
                 r'\b(?:movie|film)\b[^()]*\(\s*(?:19|20)\d{2}\s*\)',re.I)
# "Scene" in news and culture titles: crime scene, at the scene, music scene.
NEWS_SCENE=re.compile(r'\b(?:crime|accident|shooting|crash|fire|music|rap|drill|art|club|street|local|political|tech|startup|fashion)\s+scenes?\b|'
                      r'\b(?:at|on|from|to|near|behind)\s+the\s+scenes?\b|\bbehind[- ]the[- ]scenes\b',re.I)
FRANCHISE=re.compile(r'\b(?:marvel|mcu|avengers?|captain america|steve rogers|iron ?man|tony stark|thor|loki|hulk|black widow|'
                     r'spider-?man|peter parker|doctor strange|guardians of the galaxy|deadpool|wolverine|x-men|black panther|'
                     r'thanos|star wars|darth vader|mandalorian|harry potter|hogwarts|game of thrones|house of the dragon|'
                     r'the boys|homelander|breaking bad|better call saul|the office|stranger things|squid game|pixar|toy story|'
                     r'shrek|minions|batman|the joker|superman|dark knight|justice league|lord of the rings|the hobbit|john wick|'
                     r'fast (?:and|&) furious|jurassic (?:park|world)|transformers|mission impossible|james bond|top gun|'
                     r'the godfather|peaky blinders|walking dead|rick and morty|the simpsons|family guy|spongebob|succession|'
                     r'yellowstone|the sopranos|euphoria|the bear|severance|wednesday addams|oppenheimer|interstellar|gladiator)\b',re.I)
FRANCHISE_REUSE=re.compile(r'\b(?:scenes?|clips?|edit|edits|moments?|4k|hd|1080p|compilation|supercut|tribute|best of|full fight|'
                           r'(?:19|20)\d{2})\b|\s\|\s',re.I)
REUPLOAD_NOTE=re.compile(r"\bi\s+(?:do\s+not|don'?t)\s+own\b|\ball\s+rights\s+(?:go|goes|belong|belongs)\s+to\b|"
                         r'\bno\s+copyright\s+infringement\s+intended\b|\bcopyright\s+(?:belongs|goes)\s+to\b|'
                         r'\bcopyright\s+disclaimer\b|\bfair\s+use\s+(?:act|disclaimer)\b|\bfor\s+entertainment\s+purposes\s+only\b',re.I)
# Trailers are studio footage too, whoever uploads them; breakdowns and reactions stay allowed.
STUDIO_PROMO=re.compile(r'\b(?:trailer|teaser|sneak peek|tv spot)\b|\bin (?:theaters|theatres|cinemas)\b|\bnow streaming\b|\bstreaming (?:on|now)\b',re.I)
SPOKEN_FORMAT=re.compile(r'\b(?:interview|podcast|press conference|red carpet|premiere|q&a|panel|vlog|gameplay|walkthrough|playthrough|'
                         r'news|arrested|lawsuit|dies|died|reveals|says|talks|responds)\b',re.I)


def scene_risk(item):
    """Plain-English reason a video looks like a movie or TV scene re-upload, or ''.

    Reaction, breakdown and review formats stay allowed, as do news and interviews that
    only mention a film or show."""
    title=str(item.get('title',''))
    description=str(item.get('description',''))[:1500]
    if COMMENTARY.search(title): return ''
    if STUDIO_PROMO.search(title):
        return 'Studio trailer or promo (re-uploads included): skipped to avoid copyright claims'
    reason='Movie or TV scene (studio footage, even when re-uploaded): skipped to avoid copyright claims'
    if SCENE.search(title) and not NEWS_SCENE.search(title): return reason
    if FRANCHISE.search(title) and FRANCHISE_REUSE.search(title) and not SPOKEN_FORMAT.search(title): return reason
    if str(item.get('categoryId','')) in FILM_CATEGORIES and not SPOKEN_FORMAT.search(title):
        return 'Film, show or trailer category upload: skipped to avoid copyright claims'
    if REUPLOAD_NOTE.search(description):
        return 'Description says the uploader does not own the footage: skipped to avoid copyright claims'
    return ''


def category_id(categories):
    """YouTube category id for yt-dlp's category names (only the ones the screen uses)."""
    names=set(categories or [])
    for name,ident in (('Music','10'),('Film & Animation','1'),('Movies','30'),('Shows','43'),('Trailers','44')):
        if name in names: return ident
    return ''


def normal_channel(item):
    name=str(item.get('channelTitle') or item.get('source') or item.get('creator') or '').strip()
    return re.sub(r'\s+',' ',re.sub(r'[\u2122\u00ae|•·:()\[\]_.,!-]+',' ',name)).strip()


# ---------- Permission-first sourcing (owner 2026-12-02) ----------
# On 2026-12-01 the channel received its first copyright strike: a clip cut from Tyrone Magnus's
# "Voltron - Official Teaser Trailer | Reaction!" was taken down at his request. The old guard allowed
# reactions and commentary, assuming only studios and networks file claims. That was wrong: every
# creator owns their own uploads and can file a takedown, and three strikes end a channel.
# The owner asked for as close to zero strike risk as possible, so sourcing is now permission-first:
# a video is used only when its uploader chose a reuse licence (YouTube's Creative Commons, CC BY)
# or its channel is on the owner's permission list in config/copyright.json. Block lists still apply
# on top. No list can guarantee zero risk (an uploader can mark someone else's footage as CC), which
# is why the studio, scene, trailer and re-upload checks above still run on licensed videos too.
MODES=('permission_only','blocklist')
# People who have filed takedowns against this channel. Any channel whose name contains the name,
# the channel ids, and any video whose description names the contact address are skipped for good.
STRIKE_FILERS=[dict(name='Tyrone Magnus',channel_ids=['UCs95gwav7frv5HTVqAGa7uQ'],contacts=['tyronemagnusmedia'],
                    strike=dict(date='2026-12-01',our_video='eLerzwsqLhc',source_video='1mqLRT1sgxg'))]
# Do-not-clip creators: large creators and their clip channels (they or their teams enforce their
# rights and fans recognise their footage instantly), plus every creator this channel already clipped
# before 2026-12-02 (each one is a person who may find the clip and file a takedown). Skipped as channel names (with suffixes such as "Clips",
# "Live", "TV") and as names in a video title, unless the owner lists the channel as permitted.
PROMINENT_CREATORS=[
    'mrbeast','beast reacts','mrbeast gaming','kai cenat','ishowspeed','adin ross','xqc','asmongold','zackrawrr','jynxzi',
    'sketch','duke dennis','agent 00','fanum','amp','yourrage','plaqueboymax','lacy','stableronaldo','n3on','sneako',
    'pokimane','ludwig','hasanabi','mizkif','nickeh30','ninja','tfue','sypherpk','lazarbeam','muselk','ssundee',
    'pewdiepie','markiplier','jacksepticeye','penguinz0','moistcr1tikal','videogamedunkey','dunkey','smosh','sml',
    'vanossgaming','dream','georgenotfound','technoblade','sidemen','ksi','miniminter','w2s','behzinga','vikkstar123',
    'logan paul','jake paul','impaulsive','dude perfect','mark rober','veritasium','linus tech tips','mkbhd',
    'marques brownlee','unbox therapy','fireship','digital foundry','any austin','emergency awesome','heavy spoilers',
    'nerdrotic','critical drinker','the critical drinker','new rockstars','screen junkies','cinemawins','cinemasins',
    'h3 podcast','h3h3productions','h3 podcast highlights','theo von','flagrant','andrew schulz','powerfuljre','joe rogan',
    'jre clips','full send podcast','nelk','no jumper','fresh and fit','the diary of a ceo','lex fridman','hasan piker',
    'charlie kirk','ben shapiro','piers morgan uncensored','tucker carlson','the joe budden podcast','club shay shay',
    'druski','deshae frost','kevin hart','thinknoodles','techy plays','foltyngaming','nemsk','tgg','westjett',
    'tmartn2','iambeanz','modest pelican','lucas blue','vuvie','boltmotivation','breaking eighty','tyrone magnus',
    'dhu realm','one media coverage','blushcrunch studio','movietrailers entertainment','nerdrotic daily','gaga gaming']
# Generic words that are also creator names: matched as a channel name only, never in titles.
PROMINENT_CHANNEL_ONLY={'sketch','amp','lacy','dream','ninja','dunkey','tgg','sml','sidemen','nelk','flagrant','vuvie'}
CREATOR_SUFFIX=r'(?:\s+(?:clips?|live|tv|highlights?|reacts?|reactions?|vods?|plus|shorts|daily|official|archive|extra|moments|uncut|podcast|gaming|2|3|too|again|fan\s*page|fans|channel))*'
PROMINENT_CHANNEL=re.compile(r'^(?:the\s+)?(?:'+'|'.join(re.escape(x) for x in PROMINENT_CREATORS)+r')'+CREATOR_SUFFIX+r'$',re.I)
PROMINENT_TITLE=re.compile(r'(?<![\w@])(?:'+'|'.join(re.escape(x) for x in PROMINENT_CREATORS if x not in PROMINENT_CHANNEL_ONLY)+r')(?:\'?s)?(?!\w)',re.I)
CC_LICENSE=re.compile(r'creative\s*commons?|^creativecommon$|\bcc[\s-]?by\b',re.I)


def copyright_settings():
    """Owner settings in config/copyright.json.

    mode: permission_only (default) or blocklist. permitted_channels / permitted_channel_ids:
    channels that gave written permission to clip them. block_channels / block_channel_ids: never
    used. allow_channels: names never treated as rights holders by the name match (old setting;
    it is not reuse permission)."""
    import json
    from pathlib import Path
    path=Path(__file__).resolve().parent/'config'/'copyright.json'
    try: data=json.loads(path.read_text()) if path.exists() else {}
    except (OSError,ValueError): data={}
    names=lambda values:{normal_channel(dict(source=x)).casefold() for x in values or [] if str(x).strip()}
    ids=lambda values:{str(x).strip().casefold() for x in values or [] if str(x).strip()}
    mode=str(data.get('mode') or 'permission_only')
    return dict(mode=mode if mode in MODES else 'permission_only',
                allow=names(data.get('allow_channels')),block=names(data.get('block_channels')),
                block_ids=ids(data.get('block_channel_ids')),permitted=names(data.get('permitted_channels')),
                permitted_ids=ids(data.get('permitted_channel_ids')))


def copyright_overrides():
    """(allow_channels, block_channels) from config/copyright.json, kept for older callers."""
    cfg=copyright_settings()
    return cfg['allow'],cfg['block']


def is_creative_commons(item):
    """True when the uploader chose YouTube's Creative Commons licence (CC BY: reuse allowed)."""
    return bool(CC_LICENSE.search(str(item.get('license') or '').strip()))


def channel_id(item):
    return str(item.get('channel_id') or item.get('channelId') or '').strip().casefold()


def strike_filer(item):
    """The strike filer this video belongs to (channel name, id or contact address), or ''."""
    channel=normal_channel(item).casefold(); ident=channel_id(item)
    text=(str(item.get('title',''))+' '+str(item.get('description',''))).casefold()
    for filer in STRIKE_FILERS:
        if filer['name'].casefold() in channel or ident in {x.casefold() for x in filer['channel_ids']}:
            return filer['name']
        if any(c in text for c in filer['contacts']) or filer['name'].casefold() in str(item.get('title','')).casefold():
            return filer['name']
    return ''


def permitted(item, cfg=None):
    cfg=cfg or copyright_settings()
    ident=channel_id(item)
    return normal_channel(item).casefold() in cfg['permitted'] or bool(ident and ident in cfg['permitted_ids'])


def copyright_risk(item):
    """Plain-English reason not to use a video, or ''.

    Order: strike filers and the owner's block list always win; then do-not-clip creators and their clip
    channels (unless the owner has their permission); then rights holders, official cuts, trailers
    and scenes; and finally, in permission_only mode, the video must carry a Creative Commons
    licence or come from a permitted channel. These are estimates from metadata, not legal advice."""
    cfg=copyright_settings()
    channel=normal_channel(item); key=channel.casefold(); ident=channel_id(item)
    filer=strike_filer(item)
    if filer:
        return f'{filer} filed a copyright strike against this channel: never used again, to avoid copyright claims'
    if key in cfg['block'] or (ident and ident in cfg['block_ids']):
        return f'Blocked channel ({channel or ident}): skipped to avoid copyright claims'
    allowed=permitted(item,cfg)
    title=str(item.get('title',''))
    if not allowed:
        if channel and PROMINENT_CHANNEL.match(channel):
            return f'Creator on the do-not-clip list ({channel}): skipped to avoid copyright claims'
        named=PROMINENT_TITLE.search(title)
        if named:
            return f'Footage of a creator on the do-not-clip list ({named.group(0)}): skipped to avoid copyright claims'
    if key not in cfg['allow'] and channel and RIGHTS_HOLDER.match(channel):
        return f'Official rights-holder channel ({channel}): skipped to avoid copyright claims'
    if OFFICIAL_CUT.search(title) and not COMMENTARY.search(title):
        return 'Official studio, network or publisher cut (trailer, clip or episode): skipped to avoid copyright claims'
    # Reactions to trailers and official cuts carry two owners' rights (the studio's and the reactor's).
    if cfg['mode']=='permission_only' and (OFFICIAL_CUT.search(title) or STUDIO_PROMO.search(title)):
        return 'Reaction or breakdown built on a trailer or official cut: skipped to avoid copyright claims'
    scene=scene_risk(item)
    if scene: return scene
    if cfg['mode']=='permission_only' and not allowed and not is_creative_commons(item):
        return 'No reuse permission (not Creative Commons, channel not on the permission list): skipped to avoid copyright claims'
    return ''


def source_audit(records):
    """Which already-posted clips the current rules would refuse. records: dicts with the
    source metadata (title, creator/source, license, channel_id) plus video_id. Returns the risky ones."""
    risky=[]
    for record in records:
        reason=copyright_risk(dict(record,source=record.get('creator') or record.get('source','')))
        if reason: risky.append(dict(record,reason=reason))
    return risky


def screen(item):
    title=item.get('title','').lower()
    channel=item.get('channelTitle',item.get('source',item.get('creator',''))).lower()
    description=item.get('description','').lower()
    reaction=bool(re.search(r'\b(reacts?|reacting|reaction|reactions)\b|first time (hearing|listening)',title))
    trailer=bool(re.search(r'\b(trailer|teaser)\b',title))
    # A genre or the word "dance" alone may just be a song title.
    dance=bool(re.search(r'\b(choreography|choreo|dancing|dancers)\b|'
                         r'\bdance\s+(challenge|cover|tutorial|performance|battle|routine|practice|compilation)\b|'
                         r'\b(african|amapiano|azonto)\b.*\bdance\b|\btiktok\b.*\bdance\b|#dancechallenge',title))
    spoken_format=bool(re.search(r'\b(interview|podcast|conversation|debate|gameplay)\b',title))
    official=bool(re.search(r'\bofficial\s+(music\s+)?(video|audio|visuali[sz]er|lyric(?:s)?(?: video)?)\b',title))
    release_label=bool(re.search(r'\b(music video|lyric(?:s)?(?: video)?|visuali[sz]er|official audio|audio only)\b|'
                                 r'(?<!\w)m\s*/?\s*v(?!\w)|\((audio|remix|sped up|slowed(?: down)?)\)',title))
    if (official or release_label) and reaction:
        reaction=bool(re.search(r'\breact(?:s|ing)?\s+to\b|\breaction\s+to\b|first time (hearing|listening)|^reaction\s*[:|]|\breactions?\s*[!?.]*$',title))
    artist_channel=('vevo' in channel or channel.endswith(' - topic'))
    music_category=str(item.get('categoryId',''))=='10'
    auto_music='provided to youtube by' in description or 'auto-generated by youtube' in description
    release=official or release_label or music_category or artist_channel or auto_music
    # A Music category upload must clearly be an allowed editorial/visual format.
    # Never exempt a release solely because it mentions amapiano, dance, or a genre.
    allowed_format=reaction or trailer or spoken_format or (dance and not official and not release_label)
    if release and not allowed_format:
        return dict(eligible=False,reason='Standalone music video/audio or Music-category release',kind='music_release',language_status='unchecked')
    risk=copyright_risk(item)
    if risk:
        return dict(eligible=False,reason=risk,kind='copyright',language_status='unchecked')
    audio=str(item.get('defaultAudioLanguage',item.get('audio_language','')) or '').lower()
    english=audio=='en' or audio.startswith('en-') or audio=='eng'
    visual=dance and not reaction and not trailer
    if audio and not english and not visual:
        return dict(eligible=False,reason='Declared audio is not English',kind='spoken',language_status=audio)
    kind='reaction' if reaction else 'trailer' if trailer else 'dance' if dance else 'spoken'
    language='English declared' if english else 'Visual dance — review dialogue' if visual else 'Language needs verification'
    return dict(eligible=True,reason='Matches channel screening rules',kind=kind,language_status=language)

def source_problem(item):
    """Plain-English reason a discovered video cannot be processed, or '' when it can.

    Uses only fields already present in the saved metadata, so stale saved results
    are filtered as well as new scans."""
    live=str(item.get('live_status') or item.get('liveBroadcastContent') or '').lower()
    if live in ('live','is_live','upcoming','is_upcoming','post_live'):
        return 'Still live, upcoming or still processing after a live stream'
    if item.get('live_started') and not item.get('live_ended'):
        return 'Still live, upcoming or still processing after a live stream'
    seconds=item.get('duration_seconds')
    if seconds is not None:
        if seconds<MIN_SOURCE_SECONDS: return f'Shorter than {MIN_SOURCE_SECONDS} seconds'
        if seconds>MAX_SOURCE_SECONDS: return f'Longer than {MAX_SOURCE_SECONDS//60} minutes'
    if item.get('age_restricted'): return 'Age-restricted (needs a signed-in download)'
    if item.get('privacy') not in (None,'','public'): return 'Not a public video'
    if item.get('upload_status') not in (None,'','processed'): return 'YouTube is still processing this video'
    if item.get('region_blocked'): return 'Blocked in your region'
    if item.get('unsupported'): return 'Could not be downloaded earlier: '+str(item['unsupported'])[:160]
    return ''


def visible_candidates(items):
    """Re-screen saved results too; never show excluded releases after an update."""
    result=[]
    for item in items:
        decision=screen(item)
        if decision['eligible']: result.append(dict(item,policy=decision))
    return result


# Niches (owner 2026-11-24: "easily clickable shorts in many niches"). Used to keep the
# shortlist and the posting order varied and to learn which niches the channel's viewers like.
NICHES=[
    ('GTA 6 and gaming',r'\b(gta\s*-?\s*(?:6|vi)|gta6|gameplay|gaming|gamer|fortnite|minecraft|call of duty|playstation|xbox|nintendo)\b'),
    ('World news',r'\b(war|iran|israel|gaza|russia|ukraine|china|taiwan|nato|missile|strike|sanction|ceasefire|un security|geopolit|border|refugee|summit)\b'),
    ('Politics',r'\b(politic\w*|president|senate|congress|election|vote|minister|parliament|trump|biden|harris|white house|governor|mayor|campaign|debate)\b'),
    ('Crime and incidents',r'\b(arrest\w*|police|caught on camera|crash|fire|shooting|robbery|chase|incident|accident|evacuat\w*|explosion|rescue|storm|flood|earthquake)\b'),
    ('Celebrities',r'\b(celebrit\w*|red carpet|paparazzi|premiere|met gala|oscars|grammys?|kardashian|beyonc\w*|taylor swift|drake|rihanna|diddy|kanye|actor|actress|singer|rapper)\b'),
    ('Football',r'\b(champions league|premier league|football|soccer|mbapp\w*|messi|ronaldo|haaland|real madrid|barcelona|arsenal|chelsea|liverpool|man(?:chester)? (?:united|city))\b'),
    ('Sports',r'\b(nba|nfl|mlb|ufc|boxing|tennis|basketball|lebron|curry|olympic\w*|athlete|f1|formula 1|golf|wrestl\w*|fight|knockout)\b'),
    ('Streamers and creators',r'\b(streamer|kai cenat|ishowspeed|speed|adin ross|mrbeast|twitch|kick|creator|influencer|youtuber|vlog\w*)\b'),
    ('Money and business',r'\b(billion\w*|million\w*|stock\w*|market|crypto|bitcoin|elon|musk|ceo|business|startup|tesla|amazon|apple|salary|rich)\b'),
    ('Tech and engineering',r'\b(ai|robot\w*|engineer\w*|invention|hack|mechanism|tech|iphone|spacex|nasa|rocket|space|science|experiment|machine)\b'),
    ('Dance and music culture',r'\b(dance|amapiano|afrobeats?|azonto|choreo\w*|tiktok|concert|festival|music reaction)\b'),
    ('Movies and TV',r'\b(movie|film|trailer|series|season|episode|netflix|marvel|cinema|box office|anime)\b'),
    ('Interviews and debates',r'\b(interview|podcast|debate|heated|confront\w*|argument|clapback|responds?|reacts?)\b')]
NICHE_NAMES=[name for name,_ in NICHES]+['Viral moments']


def niche(item):
    """The first matching niche for a video or clip (title, then description start)."""
    text=' '.join(str(item.get(k,'')) for k in ('title','source_title','discovered_via'))+' '+str(item.get('description',''))[:300]
    for name,pattern in NICHES:
        if re.search(pattern,text,re.I): return name
    return 'Viral moments'


CLICK_WORDS=r'\b(slams?|destroys?|exposed?|reacts?|responds?|confronts?|caught|insane|crazy|shocking|unbelievable|first time|finally|banned|fired|arrested|leaked?|record|history|breaking|just|live reaction|goes viral|walks? off|storms? off|breaks? down|cries|apolog\w*|refuses?|warns?|reveals?|admits?|chaos|meltdown|wins?|loses?|vs\.?)\b'
DULL_WORDS=r'\b(compilation|part \d+|ep(?:isode)?\.? ?\d+|full (?:stream|podcast|video|interview|show|match)|vod|day \d+|week \d+|#shorts|asmr|lofi|playlist|livestream|live stream|stream highlights|unboxing|tutorial|how to)\b'


def clickability(item):
    """0-20 estimate of how clickable a title is: a concrete subject, a number, tension or news.
    A heuristic on the title only, used as a tie-breaker in ranking, never as a filter."""
    title=str(item.get('title',''))
    score=0
    names=re.findall(r'\b[A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,})*\b',title)
    if names: score+=4 if len(names)>=2 else 3
    if re.search(r'\d',title): score+=3
    score+=min(8,4*len(re.findall(CLICK_WORDS,title,re.I)))
    if '?' in title or re.search(r'\b(why|how|what happened|nobody expected)\b',title,re.I): score+=2
    if 25<=len(title)<=90: score+=3
    if re.search(DULL_WORDS,title,re.I): score-=8
    if title.isupper() and len(title)>20: score-=2
    return max(0,min(20,score))
