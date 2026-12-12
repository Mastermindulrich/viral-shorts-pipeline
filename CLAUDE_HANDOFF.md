# Viral Moment Clips — Shared Handoff (Claude and Codex/ChatGPT)

Updated: 2026-12-09 (America/Toronto)
Canonical repository: `https://github.com/Mastermindulrich/viral-shorts-pipeline`
Canonical GitHub branch: `main`
Last recorded state: see the newest entry in `PROJECT_COLLABORATION_LOG.md`.

## 0. Start here — rules for every AI assistant

The owner (Ulrich) switches between Claude and Codex/ChatGPT on this repository. Two files are the shared memory: this handoff (current state and rules) and `PROJECT_COLLABORATION_LOG.md` (dated chronology: what changed, why, tests). `AGENTS.md` and `CLAUDE.md` point both tools here. Each assistant, in every session:

1. Read this file, then `PROJECT_COLLABORATION_LOG.md`, then `git log -5`.
2. Run `python -m unittest discover -s tests -v` before editing and record the result.
3. **Never remove or rewrite another assistant's features while editing nearby code.** Start from the latest `main` (pull first) and edit in place; do not paste in an older copy of a file. A failing test written by the other assistant describes required behavior: fix the code, not the test, unless the owner changed that rule.
4. Keep every rule in section 2 and the workflow in section 3.
5. In the same commit or PR as any change: append a dated entry to `PROJECT_COLLABORATION_LOG.md` (assistant, commit/PR, what changed, decisions and why, tests run and results) and update any section here whose facts changed.
6. Commit only when the complete suite passes. Never commit secrets, OAuth tokens or `data/`.

## 1a. Anime Studio (new product, 2026-12-09)

The owner is turning the channel into an AI anime series about life in Abidjan (about 10-minute episodes, French with Ivorian/Nouchi flavour) and asked for "my own anime making software that we could scale and sell": text to scenes to shots to full video to YouTube, with no manual editing. It lives in `anime_studio/` as a separate package (own README with plan and architecture, own tests in `tests/test_anime_studio.py`, own data in `data/studio/`, own launcher `Studio.command`, own extra dependencies in `requirements-studio.txt`, web app on port 8765). Its only link to the clip pipeline is YouTube sign-in: `anime_studio/publish.py` calls `pipeline.credentials`, `verify_channel`, `quota_refusal`, `dropped_connection` and `UPLOAD_RESUME_WAITS`. Keep those names stable or update `publish.py` with them.

Rules for the studio:
- Providers are called only through `anime_studio/providers.py`; `mode: demo` (or no key) never spends. Keys live in `data/studio/secrets.json` (mode 600) or the environment, never in Git.
- The budget guard (`produce.Producer.charge`) runs before every paid call; default $45 per episode.
- Shot mix caps: hero ≤ 15%, still ≥ 40% (`breakdown.balance_kinds`).
- Episodes upload in category 1 (Film & Animation), language `fr`, private by default or scheduled (`publishAt` forces private); a receipt is reserved before upload and a second send is refused. No "Source:" line (original content).
- The clip pipeline's 15–180 s, English-only and copyright rules in section 2 apply to clips, not to studio episodes.
- Autopilot for GTA/viral clips stays paused (owner choice) and is not used by the studio.
- The studio runs as its own launchd job `com.viralmomentclips.studio` (`app_runtime.install_studio`, `.venv/bin/python -m anime_studio serve --no-browser`, KeepAlive, log `data/logs/studio.log`) so http://127.0.0.1:8765 works after a restart or a closed Terminal. `Studio.command`, `install` and Update app set it up; `~/Applications/Anime Studio.app` opens the page.

## 1. Product goal

This project is a local macOS application for operating the user's YouTube Shorts channel, **Viral Moment Clips**. It discovers recent YouTube videos, identifies strong short-form moments, creates vertical clips with original audio, helps the owner review them, and uploads approved clips to YouTube.

The channel targets English-speaking viewers. The user wants high-interest, recent, newsworthy and unofficial-looking moments whenever possible:

- Champions League and football/soccer moments
- major sports people and truly viral sports moments
- sports controversies and apologies, such as an athlete addressing a controversy
- influencers and influencer lifestyle moments
- streamers and gaming personalities
- surprising incidents and things that just happened
- hot interviews, debates and revealing conversations
- African urban dance, amapiano, afrobeats, azonto and TikTok dance challenges
- movie trailers and short movie/fan cuts
- engineering hacks, inventions, mechanisms and clever demonstrations
- sexy/celebrity viral footage, red carpets, paparazzi, fashion and premieres
- music reactions are allowed

Standalone official artist music videos/audio are excluded. Music-category uploads are also screened out unless the title and metadata clearly indicate an allowed reaction, interview, trailer or visual dance format. This is heuristic metadata screening, not a verified copyright or ownership system.

The user prefers unofficial/independent uploads because they often perform better as Shorts, but the app must treat independent status as an estimate. It must not claim that a channel is unofficial merely from weak metadata clues.

The user wants minimal input, but final review and the user's external permission/licensing decision remain explicit. The app records a permission reference; it does not verify rights.

## 2. Non-negotiable content rules

- The former 60-second cap is removed. New clips are 15–180 seconds, with the shortest coherent self-contained cut preferred. The 180-second ceiling is checked in validation, rendering, approval and upload, including measured media duration.
- Automatically edited dialogue must be English. High-confidence non-English transcription blocks automatic dialogue editing.
- Visual dance, sports action and other silent/visual moments can be selected manually.
- Original audio is preserved. There is no narration or synthetic voice.
- Titles, descriptions and explanations are written in English.
- Clips must have a coherent opening/setup and a complete payoff. Avoid mid-sentence cuts, ads, intros, topic changes, context-dependent fragments and unsupported claims.
- Videos are uploaded with `privacyStatus=public` immediately after approval. YouTube processing can still delay playback.
- The app verifies the expected YouTube channel before upload. Expected channel name is Viral Moment Clips; expected ID is `UC66Gf5TgUNxGHM7DbPUqrSw`.
- Upload attempts reserve a receipt before network upload to avoid automatic duplicate retries after ambiguous failures.
- Cross-job duplicate guard: upload is refused when any earlier receipt (uploaded or uncertain) has the same `source_url` and overlaps at least 50% of the shorter clip, or its approved video bytes are identical (`pipeline.upload_conflicts`). New receipts also store `source_url`, `start` and `end`. Review & publish shows these as warnings, and a multi-clip publish continues past a blocked clip, then reports "N of M clips not published".
- Daily upload attempt limit is stored in `config/settings.json` and currently defaults to 20 UTC-day attempts.
- **Autopilot (owner decision 2026-11-22):** the owner asked for at least 3 posts a day with no intervention. `autopilot.py` publishes clips it prepared itself **without a manual review** (it approves them in code, binding the same job/video hashes). Clips made from the dashboard still wait in Review and are never auto-published. All other rules above still apply to autopilot clips. Descriptions credit the original creator, and the source link is appended at upload.
- **Post every ready clip (owner decision 2026-11-22):** "post as many as you have, do not limit to 3". `daily_target` is a minimum; after the due clips, each hourly tick between `extra_start` (9) and `extra_end` (23) local time publishes one more ready autopilot clip (`post_extra`, default on). The YouTube Data API's default quota (10,000 units/day; one upload costs about 1,600, each scan about 400) realistically allows around 5 uploads a day; a quota error keeps the clip for the next tick.
- **Captions never block a clip (owner decision 2026-11-22):** "you can post without captions". `pipeline.render` drops burned-in subtitles and still renders when libass is missing, the caption transcript cannot be read, no text overlaps the clip, or FFmpeg fails while burning them (it re-encodes without the subtitle filter). The job gets `caption_status='Posted without burned-in subtitles: <reason>'` and no `transcript` key. English subtitles stay the default whenever they work.
- **Discovery mix (owner decisions 2026-11-22):** the channel covers viral moments across the spectrum: news, politics, geopolitics, celebrities, sports, culture, plus GTA 6 while it trends. Each scan (budget 4) runs 2 searches from today's top Google Trends searches (`scouting.trending_queries`, US/GB/CA feeds, cached 1 h in `data/trending.json`; X/Twitter trends need a paid API so they are not used), the trending searches put the news desk's buzz terms first when `data/newsdesk/trending-terms.json` is under 6 h old (`scouting.newsdesk_terms`: X, Reddit and Trends terms by weight), 1 rotating GTA 6 gameplay search (`content_policy.FOCUS`, preference `focus`, `''` turns it off), and 1 rotating topic. New topics: Breaking news today, Politics today, World news and geopolitics, Celebrity news. Ranking boosts: trending finds +12 (`TRENDING_BOOST`), GTA +8 (`FOCUS_BOOST`); both pass the category filter. GTA clips upload in YouTube category 20 (Gaming) via `job['category_id']`.

- **News desk (owner decision 2026-11-22):** the channel covers viral moments across the spectrum (world news, geopolitics, politics, celebrities, sports, records, viral incidents): whatever made the buzz today or the days before. `newsdesk.py` scans Google News topic feeds, major outlet RSS, Google Trends, X trending topics (trends24.in) and Reddit. Trends, X and Reddit only **boost** a story; a story is used only when real outlets reported it (two outlets, or one major outlet in `newsdesk.MAJOR`). Suicide, child abuse and sexual-assault stories are skipped. Headlines/facts written by the local editor must pass `newsdesk.grounded` (every number and capitalised name appears in the reports), otherwise the outlet headline is used.
- **News footage → clips:** for the hottest stories, autopilot searches YouTube for this week's footage (yt-dlp search, no API quota), adds matches to discovery with `news_story`, runs the normal `scouting.refresh` screening and alternates news footage with its other picks. Clips then go through the usual 15–180 s English editorial path.
- **Headline images (owner 2026-11-22):** do **not** turn image cards into Shorts and do **not** put an AI label on them. `newsdesk.make_images` saves 1080×1350 cards (kicker pill, huge headline with a yellow highlight, up to two facts, source line) plus a caption JSON under `data/newsdesk/images/<date>/`. Backgrounds come from a local Ollama image model (`x/z-image-turbo`, macOS, downloaded automatically at most once a day) and are always **stylised illustration, never photorealistic and never real people**, so they cannot pass as real photos of an event; without the model a designed gradient is used. **Posting (owner choice 2026-11-23): the channel's Posts (Community) tab.** YouTube's Data API cannot create posts, so `community.py` drives Chrome with Playwright using its own saved sign-in (`data/community-browser`, one-time `.venv/bin/python community.py login`). Autopilot posts one pending image per tick from 9:00 to 23:00 (`autopilot.community_posts`); each image JSON records posted/attempts/last_error, at most 3 attempts, failure screenshots in `data/newsdesk/community-errors/`, `community.py check` reports sign-in and the create-post box without posting. Signed out → one macOS notification a day. Selectors were tested on a mock page only; YouTube can change its page.
- **Permission-first sourcing (owner decision 2026-12-02, supersedes the "footage from other people posting is fine" part below):** on 2026-12-01 the channel got its first copyright strike. YouTube removed `eLerzwsqLhc` ("Henry Cavill's Role in Voltron"), cut from Tyrone Magnus's "Voltron - Official Teaser Trailer | Reaction!" (`1mqLRT1sgxg`, channel `UCs95gwav7frv5HTVqAGa7uQ`, contact TyroneMagnusMedia@gmail.com). The old guard allowed reactions and commentary, but every creator owns their uploads and can file a takedown (three strikes close the channel). The owner asked for as close to zero strike risk as possible. `content_policy.copyright_risk` now runs, in order: (1) `STRIKE_FILERS` (Tyrone Magnus: any channel name containing it, his channel id, or his contact address in a description; permission never overrides this); (2) owner `block_channels` / `block_channel_ids`; (3) `PROMINENT_CREATORS`, the do-not-clip list of large creators, their clip channels ("Clips", "Live", "TV" suffixes) and every creator clipped before 2026-12-02, by channel name and by name in a title (lifted only by written permission); (4) the rights-holder, official-cut, trailer and scene rules below; (5) in `permission_only` mode, reactions/breakdowns of trailers and official cuts are refused too; (6) in `permission_only` mode the video must be Creative Commons (YouTube `status.license == creativeCommon`, yt-dlp `license` text) or come from `permitted_channels` / `permitted_channel_ids` in `config/copyright.json`. `mode` defaults to `permission_only` even when the file is missing or broken; `blocklist` restores the older, riskier behavior. Discovery searches pass `videoLicense=creativeCommon`, the news desk's yt-dlp search adds the CC filter (`sp=EgQIAzAB`), one permitted channel's new uploads are searched per scan, `scouting.refresh` stores each video's licence and channel id, `preparation.import_video` saves them in `source.json`, and `autopilot.source_risk` re-checks queued clips (older clips with no licence on record are held back). CC clips credit the creator and note the CC BY licence. Topics "Movie trailers", "Music reactions" and "Movie scenes and fan cuts" are retired (`RETIRED_TOPICS`), and the streamer topic no longer names streamers. `python app_runtime.py copyright-audit` (read-only) lists posted clips the current rules refuse in `data/copyright-audit.json`. No list guarantees zero risk: an uploader can mark someone else's footage as CC, and CC videos can contain third-party music (Content ID claims, not strikes).
- **Copyright guard (owner decision 2026-11-24):** "avoid clipping content very susceptible to copyright strikes like official music videos or official movie clips from official channels like HBO or Disney, though footage from other people posting is fine." `content_policy.copyright_risk` (called inside `screen`, so discovery, import and preparation all apply it) skips channels matching `RIGHTS_HOLDER` (studios and streamers, TV networks, news networks, record labels, game publishers, sports leagues and broadcasters, Movieclips-style channels) and titles matching `OFFICIAL_CUT` (official trailer/teaser/clip/promo, full episode, full movie, "| Movieclips") unless the title is commentary (reaction, breakdown, explained, review...). Owner overrides: `config/copyright.json` `allow_channels` / `block_channels`. The test case "New Film Official Trailer" from a studio is now ineligible (rule changed by the owner); its reaction stays eligible. Topic queries no longer search for official trailers or film clips. **Movie/TV scenes (2026-11-24, after three Marvel trailer cuts were posted on 2026-11-23 before the guard reached the Mac):** `content_policy.scene_risk` (inside `copyright_risk`) also skips, whoever uploaded it: any trailer/teaser/TV spot/"in theaters"/"now streaming" title (`STUDIO_PROMO`), scene titles (`SCENE`: "fight scene", "scene |", S04E08, "(2014)" film years, "4K clips"; news uses such as "crime scene" and "behind the scenes" stay allowed via `NEWS_SCENE`), big franchise names with reuse words or a " | " (`FRANCHISE` + `FRANCHISE_REUSE`, unless news/interview wording), YouTube Film & Animation/Movies/Shows/Trailers categories (`FILM_CATEGORIES`; preparation now saves these via `policy.category_id`), and descriptions saying "I do not own", "all rights go to", "no copyright infringement intended" or "copyright disclaimer". Reaction, breakdown, review and explained titles stay allowed. Saved finds are re-checked in `scouting.visible_ranked`, and `autopilot.publish_due` re-checks each queued clip's source just before upload (`autopilot.source_risk`) and skips it if a newer rule blocks it.
- **Self-repair (owner decision 2026-11-24):** robustness and failure resistance first, zero intervention. `health.py` diagnoses every autopilot failure (`CAUSES`: cause, plain-English root cause, strategy, automatic repair), logs it (`data/health/incidents.json`, `stats.json`, `fixes.json`, `breakers.json`, `repairs.json`), and `autopilot.make_clips` retries the same video once with a better approach (single best moment, upgraded yt-dlp, restarted Ollama, lighter `base` model, freed disk). `prepare_round` hides a video and teaches `learning` only when the video was the problem; Mac problems (disk, FFmpeg, sign-in, editor) stop the round without burning good videos. Optional extras use circuit breakers (`illustration`, `news-images`, `community`; a missing Posts-tab create box pauses image posts 24 h and no longer uses up the image's 3 attempts). `health.preflight` runs at the start of each tick (disk space with automatic cleanup of source videos no unposted clip needs, FFmpeg, sign-in file, old task files).
- **Uploads (2026-11-24):** `pipeline.upload` resumes the same resumable session up to 5 times on dropped connections (`UPLOAD_RESUME_WAITS`). `pipeline.release_unconfirmed` renames an `uploading` receipt older than 2 h to `upload-unconfirmed-<time>.json` only when the channel's API upload list shows no video with that title since the attempt; autopilot then re-queues the clip. Nothing is released when the API cannot be read. Found live on 2026-11-23: a broken pipe left a clip skipped forever.
- **Discovery intelligence (2026-11-24):** `content_policy.niche` (14 niches) and `clickability` (0–20 title score); `scouting.filter_ranked` adds `clickability*0.6`, `BUZZ_BOOST` 10 when the title names a news desk buzz term, `learning.niche_boost` (−4…+8 from the channel's own Shorts views, refreshed daily, ≥3 Shorts per niche) and subtracts `learning.source_penalty` (channels whose videos failed; 3 failures with no success pause the channel 14 days). `shortlist` caps each niche at 3 in a first pass, then fills. `autopilot.vary_niches` avoids posting the same niche twice in a row.

## 3. Current user workflow

The dashboard tabs are:

1. **Find videos**
2. **Make clips**
3. **Review & publish**
4. **Published**
5. **Activity & settings**

### Find videos

A scan searches rotating categories/event queries, recent YouTube search results and popular charts, enriches candidate metadata, screens out disallowed releases and ranks remaining candidates. The dashboard displays up to **10 choices per round**, with a maximum of two choices from the same channel and duplicate-title suppression.

Default saved discovery settings:

- uploaded within the last 3 days
- at least 5,000 source views
- at least 200 source views per hour
- prefer independent/unverified-looking sources
- all current policy topics unless the user narrows them

The user can save:

- categories
- 1/3/7/30-day freshness window
- minimum source views
- minimum views/hour
- source preference: Prefer independent / Any source / Exclude likely official
- specific event queries, one per line
- required keywords
- excluded keywords
- blocked exact channel names or IDs

The app distinguishes measured growth from lifetime average. Measured momentum requires at least two observations separated by 15 minutes; before that, the UI labels the signal as a lifetime average. Ranking combines momentum or average velocity, freshness, engagement, source-relative performance and event-language signals.

The shortlist can contain fewer than 10 items if fewer meet the filters. Do not fill it with weak videos merely to reach 10.

`Use this video` always remains enabled while background work runs. `Generate clips from this video` can launch directly when a saved default permission reference exists; otherwise the user enters a reference in Make clips.

`Hide this video` persists by video ID in `data/scouting-hidden.json` and removes it from later scans. Hidden items can be restored.

### Make clips

The user may start from a YouTube link or an already imported video.

For an online source, the user provides a permission/clearance reference. The app downloads a single YouTube video through yt-dlp, rejects live videos and sources over 20 minutes to keep local processing light, checks content policy, and stores an import receipt under `data/imports/`.

Automatic preparation:

1. transcribe with local faster-whisper
2. use word timestamps where available
3. map topics over the full transcript
4. propose complete 15–180 second scenes
5. rank distinct scenes
6. run a second context-audit pass against surrounding dialogue
7. validate evidence quotes, numbers, title claims, language, boundaries, payoff and non-overlap
8. render vertical previews
9. place jobs in the review queue

Default transcription model is `small`; `base`, `small` and `medium` are selectable. The local editorial model is Ollama `qwen2.5:7b`. It is called through `http://127.0.0.1:11434/api/chat` and must be installed locally. Cloud models are deliberately rejected.

Manual visual path:

`Make clips → Already imported video → Choose a visual moment manually`

The user previews the source and enters start/end seconds, an English title and a 1–180 second duration. The app attempts English transcription only on that selected interval for subtitles. It cannot visually verify a goal, stunt, facial expression or engineering demonstration, so the preview must be checked.

### Subtitles

English subtitles are enabled by default for new automated batches. Word-timed captions are preferred. A caption source/SRT is retained for each draft. If FFmpeg lacks the `subtitles`/libass filter, the app keeps an English SRT file, labels the job as “English SRT available; subtitles not burned in,” and does not pretend subtitles were burned into the MP4.

For burned-in subtitles on the user's Mac:

```bash
brew install ffmpeg-full
```

The app checks the Homebrew keg-only paths `/opt/homebrew/opt/ffmpeg-full/bin` and `/usr/local/opt/ffmpeg-full/bin` automatically. Existing exports are never silently rewritten.

### Review & publish

Every job remains in review until the user:

- watches the actual preview
- checks the title and description
- confirms audience setting
- confirms the clip is English dialogue or understandable visual footage
- clicks **Approve & publish now**, or saves as ready and later publishes one or more jobs

The approval is bound to exact job metadata and exported video bytes. A changed title, metadata or video invalidates approval.

The user wants the fewest steps possible, so “Approve & publish now” is the preferred path. Publishing uses public visibility immediately.

### Published

Published history is app-produced uploads, not every video on the channel. It supports:

- Today
- Choose a day
- Month
- Year
- All dates
- title search

Default timezone is `America/Toronto`; it can be changed in Activity & settings. New receipts save upload and YouTube publication timestamps. **Refresh publication dates from YouTube** backfills exact timestamps and current recorded visibility for older receipts without retrying or modifying uploads. Legacy receipts remain labelled as legacy UTC dates until backfilled.

**Owner changes 2026-10-29 (second request):** the permission-record field is removed from the UI; imports and approvals store the placeholder `pipeline.DEFAULT_REFERENCE` ('Owner-confirmed at approval') so receipts and approval hashes keep a reference, and the Publish press is the owner's authorization. The clip count is automatic (about one per 6 minutes of speech, 1–5; `studio` default `count='auto'`). Review & publish has per-clip **Publish now** and **Delete** (`pipeline.discard_clip`; refuses anything with an upload receipt) and **Approve & publish all**. The top of the dashboard has **Make clips automatically** (the `auto` task). Tabs are now: Find videos, Make clips from a link, Review & publish, Published, Settings.

Speed: download capped at 720p, Whisper `beam_size=1`, FFmpeg `veryfast`/crf 22, the final audit reviews only `limit+2` candidates. The final audit now merges omitted fields from the validated proposal (a 7B model often returns partial JSON, which previously failed validation and left zero clips).

### Redesign 2026-11-08 (current UI — supersedes the tab names above)

Owner asked for an Apple-style, minimal dashboard with the fewest steps from fetching to posting, no failures from unusable sources and faster rounds.

- Layout: title + Ready/Setup-needed pill; one status card (shows **Make new clips** = the `auto` task, or live progress with ETA, or the last error with remedies); tabs **Review (n)**, **Discover**, **Published**, **Settings**; **Activity and diagnostics** stays collapsed at the bottom. No sidebar. Theme: black/graphite with system blue (`.streamlit/config.toml`).
- Review: **Publish all N** at the top, then one card per clip with Title, **Publish**, **Delete**, and a Details expander (description, audience, source, alternatives, SRT). Duplicate-moment and >180 s blocks unchanged.
- Discover: paste-a-link + **Make clips**; the 10-choice shortlist as a two-column grid (thumbnail, stats, **Make clips**, Watch, Hide); **Search again**; saved **Filters**; Hidden (restore); **Skipped automatically** (exclusion reasons + unsupported videos); **Manual tools** (import only, imported videos, visual moment).
- Removed as redundant at the owner's request: "Use this video" (the link field and per-video **Make clips** cover it), the sidebar, the separate Make-clips tab and the Refresh button (the page reloads itself when a task ends).
- Source screening (step 1): `content_policy.source_problem` + `MAX_SOURCE_SECONDS=1200`, `MIN_SOURCE_SECONDS=30` are shared by discovery and import. `scouting.refresh` requests `status` and `liveStreamingDetails` (no extra quota) and drops live/upcoming, unfinished streams, >20 min, <30 s, age-restricted, non-public, still-processing and region-blocked (`home_region`, default CA) videos with a reason. `filter_ranked` applies the same check to stale saved results. `preparation.import_video` checks yt-dlp metadata (live_status, availability, age_limit, duration) before creating any folder; refused-download messages become `ValueError` (not retried). `app_runtime.import_source` records refused videos in `data/scouting-unsupported.json` so they never reappear.
- Speed: auto-run reuses a scan younger than 30 minutes; one metadata read per download; detected language is checked before transcription (non-English stops in seconds); Whisper uses all CPU cores, `condition_on_previous_text=False` and reports per-minute progress; on Macs whose FFmpeg has `h264_videotoolbox`, renders use the hardware encoder with automatic libx264 fallback.

### Premium redesign 2026-11-24 (current UI, supersedes the tab list above)

Owner: "Major user interface upgrade… premium app look and feel… feel like magic." `ui.py` holds the visual language (pure functions returning escaped HTML/CSS, tested). The top of the page is a hero with a pulsing status orb (live / working / needs you / setup), a one-sentence summary (posted today, ready, next hourly check) and four glass tiles (Posted today with progress meter, Ready to post, Self-repair, Needs you). Tabs: **Today**, **Review (n)**, **Discover**, **Published**, **Settings**. Today shows today's posted Shorts as thumbnails linking to YouTube, the niches being watched plus what learning found, the Self-repair card (needs you / handled / paused / fixed automatically) and the last autopilot run. Discover cards add niche, buzz and clickability chips. The diagnostics download now includes the self-repair report. Streamlit toolbar hidden (`client.toolbarMode = "minimal"`).

## 4. Repository architecture

- `dashboard.py` — primary Streamlit guided UI and workflow tabs
- `dashboard_legacy.py` — retained manual fallback dashboard
- `pipeline.py` — validation, FFmpeg rendering, captions, approval hashes, YouTube OAuth upload, channel guard, upload receipts, recent upload helpers
- `content_policy.py` — English/180-second/music exclusion policy, topic overlays and source classification estimate
- `scouting.py` — discovery, rotating searches, enrichment, momentum ranking, saved filters, shortlist diversity, hidden IDs and exclusions
- `editorial.py` — local Ollama semantic scene selection, topic map, ranking and final context audit
- `preparation.py` — yt-dlp import, faster-whisper transcription, SRT/caption preparation, semantic draft generation and visual caption attempt
- `studio.py` — saved production preferences and date/time filtering for publishing history; YouTube timestamp backfill
- `app_runtime.py` — durable background task state, process submission, logs, update flow, launchd installation and diagnostics
- `worker.py` — older/local worker functionality retained for compatibility
- `community.py` — posts headline images to the channel's Posts tab through a signed-in Playwright Chrome profile (`login|check|post`)
- `newsdesk.py` — news/buzz scanner (feeds, Google Trends, X, Reddit), story clustering and ranking, news footage search for clips, headline image cards (`python newsdesk.py scan|footage|images`)
- `health.py` — failure diagnosis, automatic repairs, circuit breakers, preflight and the plain-English self-repair report (`app_runtime.py health`)
- `learning.py` — per-channel success memory and per-niche performance from the channel's own Shorts
- `ui.py` — dashboard visual language (CSS, hero, tiles, cards, chips)
- `config/copyright.json` — copyright guard mode (`permission_only` default), permitted channels, block lists and legacy `allow_channels`
- `anime_studio/` — Anime Studio (section 1a): `store`, `breakdown`, `providers`, `produce`, `assemble`, `publish`, `jobs`, `server`, `web/`; run with `Studio.command` or `python -m anime_studio`
- `autopilot.py` — unattended hourly posting; also calls the news desk (`news_footage`, `news_images`), whose failures never block clips
- `config/discovery.json` — base discovery settings; updater preserves local JSON configuration
- `config/settings.json` — channel guard and daily upload limit
- `requirements.txt` — dashboard/upload dependencies
- `requirements-preparation.txt` — yt-dlp and faster-whisper
- `tests/` — unit, integration and Streamlit AppTest coverage (`tests/test_dashboard.py`)
- `Install-Mac.command` — one-time Mac installation
- `Launch.command` — launcher helper
- `README.md` — user-facing operating guide

Runtime data is under `data/` and should remain ignored by Git: OAuth secrets, token files, imported media, transcripts, jobs, exports, approvals, receipts, logs, saved discovery preferences, hidden videos and publication history.

## 5. Background task behavior

The dashboard starts a separate local worker process for `scout`, `rescreen`, `import`, `prepare`, `visual`, `publish`, `sync_history` and `update`. `data/activity.json` records status, stage, percentage and estimated remaining seconds. `data/logs/activity.log` records output. The UI fragment refreshes every three seconds and releases/re-enables controls when work completes.

The app cannot process while the Mac is asleep or shut down. Ollama must be running for semantic selection (autopilot starts it if it is closed).

**Autopilot (2026-11-22).** launchd job `com.viralmomentclips.autopilot` (`~/Library/LaunchAgents`, installed with `.venv/bin/python app_runtime.py install-autopilot`, removed with `uninstall-autopilot`) runs `app_runtime.py autopilot-tick` every hour at :07 under `caffeinate -i`. The tick starts the `autopilot` task (so the dashboard shows progress and the usual lock applies) and skips quietly when another task is running. `autopilot.run`: reconcile receipts → publish clips due by now (default slots 11:00/16:00/20:00 in the studio timezone; after the last slot the whole daily target is due) → if the ready queue is shorter than what is still needed today (minimum 1 kept ready for the next morning), prepare up to `max_rounds` new videos (focus first, three candidates per round, failed ones hidden) → publish again. Duplicate-blocked/invalid clips are skipped permanently; the daily cap and transient errors keep the clip for the next tick; expired YouTube sign-in raises and sends a macOS notification. It upgrades yt-dlp at most once a day when downloads fail with extractor errors. Files: `data/autopilot-settings.json` (enabled, daily_target, slots, max_rounds, focus_only), `data/autopilot-queue.json` (ready ids, skipped ids with reason), `data/autopilot.json` (last run summary), `data/logs/autopilot.log`. Each tick also asks the news desk for footage of the day's top stories (alternated with other picks) and makes up to two headline images (`images_per_day`, default 8). Settings → News desk toggles it, footage and images per day; files: `data/newsdesk-settings.json`, `data/newsdesk/stories.json`, `trending-terms.json` (shared buzz terms), `footage-done.json`, `image-done.json`, `images/<date>/`. Settings → Autopilot in the dashboard toggles it, sets clips per day and "Only GTA 6 videos", and has **Run autopilot now**.

Resilience (2026-10-29): network-bound tasks retry automatically (`app_runtime.retry`, never for `ValueError`). The `auto` task / **Auto-run** button scouts, picks the top unused shortlist video, imports it with the saved default permission record and prepares clips for review. `pipeline.reconcile_receipts` resolves `uploading` receipts by exact title match before each publish. Publishing a batch continues past failed clips.

## 6. Mac installation and update

The actual installed Mac project is normally `~/viral-shorts-pipeline`. The Finder app is `~/Applications/Viral Moment Clips.app`. launchd label is `com.viralmomentclips.dashboard`. Dashboard is `http://127.0.0.1:8501`.

One-time setup on the Mac:

```bash
git clone https://github.com/Mastermindulrich/viral-shorts-pipeline.git
cd viral-shorts-pipeline
bash Install-Mac.command
```

For an existing install:

1. Open the Finder app.
2. Open **Activity & settings**.
3. Click **Update app**.
4. Wait for dependency installation, tests and service restart.
5. Refresh the dashboard.

The updater fetches the upstream, accepts only a fast-forward update, preserves local JSON configuration, installs requirements, runs `python -m unittest discover -s tests -v`, and rolls back code on failure. It does not fully roll back dependency changes. Local code edits stop the updater to prevent overwriting work.

## 7. Ollama requirements and what Claude can/cannot take over

Claude can read and modify the repository after GitHub is connected, but GitHub access does **not** reproduce the user's Mac runtime. Claude will not automatically inherit:

- the Mac Python virtual environment
- FFmpeg installation
- the running Streamlit launchd service
- Ollama or the `qwen2.5:7b` model
- YouTube OAuth credentials in `data/secrets/token.json`
- local imported videos, transcripts, jobs, exports or receipts
- the user's local browser state

Claude can take over repository development immediately after connecting GitHub, because the code and this handoff are in the repository. To run the complete local pipeline on the Mac, Ollama and the local dependencies still need to be present. Claude Code can use the repository and can instruct the user to run setup commands, but it should never ask the user to paste OAuth tokens or secret files into chat or commit them.

The minimum local runtime is:

- macOS with Python 3.11+
- Git
- FFmpeg and ffprobe; `ffmpeg-full` is recommended for burned subtitles
- Ollama running locally
- Ollama model `qwen2.5:7b`
- Python dependencies installed in `.venv`
- YouTube OAuth already configured locally

Useful checks on the Mac:

```bash
cd ~/viral-shorts-pipeline
source .venv/bin/activate
ollama list
ollama run qwen2.5:7b
python -m unittest discover -s tests -v
```

Do not remove the Ollama connection from Claude merely to operate the Shorts app. The Shorts app talks directly to Ollama through its local HTTP endpoint. Claude's own GitHub connector and Ollama's model connection are separate.

## 7a. Local setup check

`.venv/bin/python app_runtime.py doctor` (and **Activity & settings → Mac setup check**) reports Python 3.11+, `.venv`, packages, FFmpeg/ffprobe, libass subtitles (optional), Ollama reachability, `qwen2.5:7b` presence (a `:latest` tag also counts) and whether `data/secrets/token.json` exists, with exact fix commands. It never reads or prints credential contents. The `prepare` task calls `editorial.require_model` before downloading or transcribing. `Install-Mac.command` creates `.venv` when missing and runs the doctor without failing installation.

## 8. Validation status

Current (2026-10-29, after the restore described in the log): 70 tests pass with dependencies installed; 2 are skipped on bare Python without Streamlit/libass. CI installs `requirements.txt` so the Streamlit AppTest runs there.

Original handoff status:

At handoff preparation:

- 54 tests pass locally
- GitHub Actions test job passed for the published update
- Streamlit AppTest passed for up-to-10 shortlist rendering, source selection, subtitle default, saved filters, date modes and history-sync dispatch
- `git diff --check` passed
- real FFmpeg render/approval tests passed
- caption capability detection and SRT fallback tests passed
- final editorial audit tests passed

GitHub Actions run that passed: `40889961521`.

## 9. Known limitations and safe next improvements

- YouTube search API quota can limit the number of searches; the app rotates topics rather than pretending to search everything at once.
- “Viral” and “unofficial” are estimates. The app measures source traction; it cannot predict Shorts performance or prove rights.
- Event freshness is based on upload/discovery date, not verified event date.
- Content policy uses title/channel/category/description/audio-language metadata and can miss or over-exclude ambiguous videos.
- The local AI editor sees transcript text, not video pixels. Visual content requires manual selection/review.
- No direct TikTok, Instagram or Twitch connector exists; content must be found/imported through supported YouTube flows.
- Autopilot needs the Mac on (asleep is fine: launchd runs a missed tick on wake; shut down is not). It cannot recover an expired YouTube sign-in by itself.
- Reposting other creators' gameplay is a rights decision the owner has made; the app credits and links the creator but does not verify permission. YouTube Content ID claims or reused-content limits are possible.
- No automatic face tracking, visual highlight detector, automatic thumbnail upload, rights verification or revenue prediction exists.
- Existing old drafts may use older policy/editor IDs; generate new batches after update for the latest selection behavior.
- The app's upload attempt cap uses UTC while history display uses a selected local timezone.

Good future work should preserve the current constraints and tests. If adding a vision model, keep it optional and local; do not silently send user media to a cloud service. If changing upload behavior, preserve public-immediately behavior and durable duplicate protection.

## 10. Instruction to give either assistant

Paste this into Claude or Codex/ChatGPT after it has access to the repository:

> Read `CLAUDE_HANDOFF.md` (especially sections 0 and 2) and `PROJECT_COLLABORATION_LOG.md` completely before changing anything. You are continuing the existing Viral Moment Clips project, not starting a new app. Pull the latest `main` and edit files in place; never replace a file with an older copy, and never remove another assistant's features or tests. Run the full test suite before and after changes; commit only when every test passes. Preserve user data, OAuth credentials, `data/`, public-immediately publishing, duplicate-upload protection, music exclusions, English-only rules, English subtitles and the 15–180 second coherent-cut rule. Keep the workflow: recent discovery → 10 strong choices → accurate complete scene selection → English subtitles → one review/approval → public upload. Never request secrets in chat. If local execution is needed, ask the owner to run `.venv/bin/python app_runtime.py doctor` and share its output. Append a dated entry to `PROJECT_COLLABORATION_LOG.md` with what you changed, why, and the test results.

## 11. Open items and next steps

Copyright strike (2026-12-02, PR from `claude/project-thread-xfjfir`): autopilot on the Mac was paused at the owner's request (`data/autopilot-settings.json` `enabled: false`, `paused_reason` set) until this guard is installed. After merging: Update app on the Mac, run `.venv/bin/python app_runtime.py copyright-audit`, then set `enabled: true` again. Expect far fewer clips: recent viral Creative Commons videos are rare, so the daily minimum of 3 may not be met; the owner can add channels that give written permission to `permitted_channels`. Before this change 113 clips were posted from other creators, studios and news networks (Netflix and Marvel trailers, BBC/Fox/ABC/MS NOW news, Asmongold, Kai Cenat...); each can still draw a takedown. The audit lists them so the owner can make them private in YouTube Studio (the app's OAuth scopes are upload + read-only, so it cannot change privacy itself). The owner said they will ask Tyrone Magnus to retract the strike.

2026-11-24 upgrade (PR from `claude/project-thread-mit269`, includes open PR #9): after merging, the owner clicks Settings → Update app. Expected on the first tick: the clip `story-v3-sub-22c83c78e76926e2-276020-332580-small` (broken pipe on 2026-11-23, receipt still `uploading`) is checked against the channel and re-queued if YouTube never got it; the Posts tab pauses for 24 h while YouTube has not enabled posts. Not verifiable from the cloud: real Ollama restarts, yt-dlp upgrade reload in-process, and the live dashboard on the Mac (headless screenshots were checked). Owner action that removes the most common "needs you" item: publish the Google Cloud OAuth consent screen to Production so the YouTube sign-in stops expiring every 7 days.

News desk (2026-11-23): images post to the Posts tab via `community.py`. Owner must run `.venv/bin/python community.py login` once on the Mac; the first live post has not been verified (selectors were tested only on a mock page). The channel's Posts tab was not visible publicly on 2026-11-23, so posting may also need YouTube to enable posts for the channel. YouTube API quota (10,000 units/day; an upload costs 1,600) allows about 6 uploads a day; ask Google for a quota extension to post more. Reposting news-network footage can draw Content ID claims.

Owner actions on the Mac (not verifiable from the cloud):
- Click **Activity & settings → Update app** after the latest fix is on `main`, then run `cd ~/viral-shorts-pipeline && .venv/bin/python app_runtime.py doctor` and fix anything marked MISSING (typically `ollama pull qwen2.5:7b`, opening the Ollama app, or `brew install ffmpeg-full`).
- Retry the source that failed scene selection and record the outcome in the log (Codex's boundary-expansion fix).

Suggested next development steps:
1. Run a real end-to-end batch with the 180-second rule and record clip-quality issues in the log.
2. Optional local-timezone view of the daily upload cap (currently UTC; see section 9).
3. Optional local vision check for visual clips (must stay local and optional).

Final review recovery: when the batch context audit produces zero usable scenes, v5 retries each audited candidate once using an explicit accepted/reason/changes verdict. All evidence, language, scores and boundary checks still apply. Failure details are saved locally in data/editorial/last-failed-review.json. Activity and diagnostics is collapsed at the bottom of the dashboard.

User-facing error guidance (2026-11-01): troubleshooting.explain maps known failures to a plain-English explanation, numbered recovery steps and optional exact command using the installed project path. All caught dashboard exceptions and background failures use show_problem; unknown errors get diagnostic-sharing steps without raw exception output. Batch failures retain separate remedies per clip. Technical tracebacks remain in collapsed diagnostics. Existing transient retries, context-review recovery and resumable upload chunk retries remain; sign-in renewal requires the owner, and uncertain uploads are never blindly retried.
