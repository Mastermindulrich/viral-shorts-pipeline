"""Push a finished episode to YouTube, reusing the clip pipeline's sign-in and channel guard.

Same safety habits as pipeline.upload: the channel is verified before any bytes move, a receipt is
reserved before the network call (an ambiguous failure never causes a silent duplicate), dropped
connections resume the same session, and a quota refusal releases the reservation for a later try.
"""
import datetime as dt
from pathlib import Path

from . import store


def metadata(series, episode, settings):
    yt = settings['youtube']
    number = episode.get('number', 1)
    title = f'{series["title"]} – Épisode {number} : {episode.get("title", "")}'.strip()
    if len(title) > 100:
        title = title[:99].rstrip() + '…'
    description = (episode.get('description') or series.get('logline') or '').strip()
    description += f'\n\n{series["title"]} – épisode {number}.\nSérie d\'animation originale, réalisée avec des outils d\'IA.'
    tags = list(dict.fromkeys([*yt.get('tags', []), *episode.get('tags', []), series['title']]))
    while len(','.join(tags)) > 480:
        tags.pop()
    snippet = {'title': title, 'description': description[:4900], 'tags': tags,
               'categoryId': str(yt.get('category_id') or '1'),
               'defaultLanguage': yt.get('default_language', 'fr'), 'defaultAudioLanguage': yt.get('default_language', 'fr')}
    status = {'privacyStatus': episode.get('privacy') or yt.get('privacy', 'private'),
              'selfDeclaredMadeForKids': bool(yt.get('made_for_kids', False))}
    if yt.get('synthetic_disclosure'):
        status['containsSyntheticMedia'] = True
    publish_at = episode.get('publish_at')
    if publish_at:
        when = dt.datetime.fromisoformat(publish_at.replace('Z', '+00:00'))
        if when.tzinfo is None or when <= dt.datetime.now(dt.timezone.utc):
            raise ValueError('The scheduled time must be in the future, with a time zone')
        status['privacyStatus'] = 'private'
        status['publishAt'] = when.astimezone(dt.timezone.utc).isoformat().replace('+00:00', 'Z')
    return {'snippet': snippet, 'status': status}


def build_service():
    import pipeline
    from googleapiclient.discovery import build
    return build('youtube', 'v3', credentials=pipeline.credentials(), cache_discovery=False)


def upload(series, episode, settings=None, service=None, sleep=None):
    import pipeline
    from googleapiclient.http import MediaFileUpload
    settings = settings or store.settings()
    root = store.episode_dir(series['id'], episode['id'])
    video = root / (episode.get('render') or {}).get('video', 'render/episode.mp4')
    if not video.exists():
        raise ValueError('Render the episode before publishing')
    receipt = root / 'render' / 'upload.json'
    previous = store.read(receipt)
    if previous and previous.get('state') in ('uploading', 'uploaded'):
        raise ValueError('This episode was already sent to YouTube (see render/upload.json). Check YouTube Studio before retrying.')
    body = metadata(series, episode, settings)
    service = service or build_service()
    channel = pipeline.verify_channel(service, settings['youtube'].get('expected_channel_id'))
    store.write(receipt, {'state': 'uploading', 'attempted_at': store.now(), 'channel': channel['id'], 'title': body['snippet']['title']})
    request = service.videos().insert(part='snippet,status', body=body, media_body=MediaFileUpload(
        str(video), mimetype='video/mp4', resumable=True, chunksize=16 * 1024 * 1024))
    response, resumes = None, 0
    sleep = sleep or pipeline.upload_sleep
    try:
        while response is None:
            try:
                _, response = request.next_chunk(num_retries=5)
            except Exception as exc:
                if pipeline.quota_refusal(exc) or resumes >= len(pipeline.UPLOAD_RESUME_WAITS) or not pipeline.dropped_connection(exc):
                    raise
                sleep(pipeline.UPLOAD_RESUME_WAITS[resumes])
                resumes += 1
    except Exception as exc:
        if pipeline.quota_refusal(exc):
            receipt.unlink(missing_ok=True)
            raise RuntimeError('YouTube upload quota reached; try again after midnight Pacific time.') from exc
        raise
    video_id = response['id']
    warnings = []
    thumb = root / (episode.get('render') or {}).get('thumbnail', 'render/thumbnail.jpg')
    if thumb.exists():
        try:
            service.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(thumb), mimetype='image/jpeg')).execute()
        except Exception as exc:  # custom thumbnails need a verified channel; the video is still fine
            warnings.append('Thumbnail not set: ' + str(exc)[:200])
    result = {'state': 'uploaded', 'video_id': video_id, 'url': f'https://www.youtube.com/watch?v={video_id}',
              'uploaded_at': store.now(), 'privacy': body['status']['privacyStatus'],
              'publish_at': body['status'].get('publishAt', ''), 'title': body['snippet']['title'], 'warnings': warnings}
    store.write(receipt, result)
    episode['upload'] = result
    episode['status'] = 'scheduled' if result['publish_at'] else 'published'
    store.save_episode(episode)
    return result
