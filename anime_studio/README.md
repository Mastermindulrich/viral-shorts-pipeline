# Anime Studio

Text in, finished anime episode out, posted to YouTube. No editing.

```
premise or script ─► scenes ─► shots ─► frames ─► animation + lip sync ─► voices + music ─► automatic cut ─► YouTube
   (Script tab)      (Claude writer or        (fal.ai: Nano Banana 2 with     (ElevenLabs)   (FFmpeg: camera moves,    (same sign-in and
                      offline parser)          character sheets, Kling)                        ducking, loudness,         channel guard as the
                                                                                               subtitles, thumbnail)      clip pipeline)
```

## Use it

1. Double-click `Studio.command` (first run installs what it needs, then opens http://127.0.0.1:8765).
2. Press **Make the free demo episode** to see the whole flow in about a minute with placeholder frames and voices. Nothing is spent.
3. In **Settings**, paste the three keys: Anthropic (writer), fal.ai (frames, animation, lip sync), ElevenLabs (voices, music). Set the budget per episode.
4. **+ New series** → describe the art style once, then **+ Episode** → paste a premise ("Koffi, 19 ans, veut gagner le concours de danse du Plateau…") or a full script → **Create and make it**.
5. Watch it in **Watch & publish**, then **Publish to YouTube** (private by default, or schedule a time). Tick "Publish when ready" when creating an episode to skip even that.

Fixing one shot: click it in **Storyboard**, change what we see, the dialogue, the kind (still, motion or hero) or the camera move, and press **Save and regenerate**. Only that shot is paid for again; the rest of the cut is reused.

Command line: `python -m anime_studio demo`, `python -m anime_studio make SERIES EPISODE --publish`, `python -m anime_studio estimate SERIES EPISODE`.

## How it keeps quality per dollar

| Lever | What the studio does |
|---|---|
| Shot mix | Every shot is a `still` (image + slow camera move, ~40%), `motion` (Kling 2.5 Turbo, ~45%) or `hero` (Kling 4.0 at 1080p, at most 15%). The writer picks; `breakdown.balance_kinds` enforces the caps. |
| Character consistency | Each character gets a reference sheet once; every frame with that character is drawn by Nano Banana 2 *edit* from those sheets. |
| Lip sync only where it shows | Kling lip sync runs only on animated shots where one visible character speaks. |
| Caching | Every asset is keyed by a hash of what made it. Re-running pays only for what changed. |
| Budget guard | The run stops before the step that would pass the episode budget (default $45). Estimated and spent cost are on the episode page. |
| One failed shot never stops an episode | It falls back to its still frame, with the error shown on the shot card. |

Prices in Settings are estimates (Kling 4.0 at $0.157/s and Kling lip sync at $0.014/s are from fal's model pages; the rest are approximate). Adjust them to your invoices.

## Why these providers

- **No Midjourney**: it has no official API, so it cannot run unattended. Nano Banana 2 on fal takes reference images, which is what keeps characters on model.
- **fal.ai** gives one key and one bill for images, Kling animation and lip sync; changing a model is a text field in Settings.
- **ElevenLabs** does both voices (multilingual, French) and instrumental music (Eleven Music API, up to 10 minutes). Suno has no official API.
- **DaVinci Resolve is optional.** It has no cloud API key; its scripting runs only inside Resolve Studio on the Mac. The studio cuts the episode itself and also writes `render/timeline.fcpxml`, which Resolve imports (File → Import → Timeline) if you ever want to finish by hand.

## Architecture

| File | Role |
|---|---|
| `store.py` | Series (style bible, characters), episodes, settings and keys under `data/studio/` (ignored by Git; keys in `secrets.json`, mode 600) |
| `breakdown.py` | Text → scenes → shots. Claude (`claude-opus-5-5`, adaptive thinking, JSON-schema output) writes from a premise or storyboards a script; an offline parser handles `NAME (emotion): line` scripts with no key |
| `providers.py` | fal.ai (images, Kling, lip sync), ElevenLabs (TTS, music) and free demo providers |
| `produce.py` | Character sheets, frames, voices, animation, lip sync, music; cost estimate, budget guard, caching |
| `assemble.py` | FFmpeg cut: Ken Burns moves on stills, fitted video, scene fades, title and end cards, voices placed per line, music ducked under dialogue, −14 LUFS, burned subtitles (SRT kept), thumbnail, FCPXML |
| `publish.py` | YouTube upload reusing `pipeline.credentials`, `verify_channel`, resumable-upload and quota helpers; receipt reserved before upload; thumbnail; schedule |
| `jobs.py` | Background runs: storyboard, produce, render, publish, or `make` (all) |
| `server.py`, `web/` | Local web app, standard library only, bound to 127.0.0.1 |

The package depends on the clip pipeline only for YouTube sign-in (`data/secrets/token.json`). It can move to its own repository with `git subtree split --prefix anime_studio` when it is ready to sell; the sign-in helpers would be copied in.

## Road to a product people pay for

1. **Now (MVP)**: one user on one Mac, own API keys, full text-to-YouTube flow, per-shot fixes.
2. **Next**: episode-to-episode memory (recurring locations as reference images too), voice design per character in the app, Shorts cut-downs of each episode for the channel, a weekly release schedule.
3. **Sellable**: hosted version (job queue + object storage instead of local files), user accounts with their own YouTube connection, usage-based billing on top of provider costs, templates per genre.
