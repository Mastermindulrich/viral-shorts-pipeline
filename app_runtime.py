"""Durable local tasks, diagnostics and macOS service lifecycle."""
import contextlib
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import traceback
import pipeline as p

STATE=p.DATA/'activity.json'
LOG=p.DATA/'logs'/'activity.log'
LABEL='com.viralmomentclips.dashboard'

def active():
    if not STATE.exists(): return {}
    state=p.read(STATE)
    if state.get('status')=='running':
        try: os.kill(state['pid'],0)
        except (ProcessLookupError,KeyError):
            state.update(status='interrupted',error='Task stopped. See diagnostics before retrying an upload.')
    return state

def start(action, payload=None):
    import fcntl
    p.DATA.mkdir(parents=True,exist_ok=True)
    with (p.DATA/'submission.lock').open('a+') as handle:
        fcntl.flock(handle,fcntl.LOCK_EX)
        return _start(action,payload)

def _start(action, payload=None):
    if active().get('status')=='running': raise RuntimeError('A task is already running. Follow its progress in Activity.')
    ident=str(time.time_ns())
    request=p.DATA/'tasks'/(ident+'.json')
    p.write(request,dict(action=action,payload=payload or {}))
    LOG.parent.mkdir(parents=True,exist_ok=True)
    with LOG.open('a') as log:
        child=subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'task',str(request)],cwd=p.ROOT,stdout=log,stderr=log,start_new_session=True)
    p.write(STATE,dict(status='running',action=action,pid=child.pid,started=dt.datetime.now().isoformat(),request=ident))
    return ident

TRANSIENT_HINTS=('timed out','timeout','temporarily','connection','network','unreachable','reset by peer','503','502','500','429','quota exceeded','rate limit','http error 5','remote end closed','name resolution','ssl')

def transient(exc):
    """Network-style failures that deserve another attempt; policy and validation errors never do."""
    if isinstance(exc,(ValueError,PermissionError,FileNotFoundError,KeyError)): return False
    if isinstance(exc,(ConnectionError,TimeoutError,OSError)) and not isinstance(exc,(FileExistsError,IsADirectoryError)): return True
    text=str(exc).lower()
    return any(x in text for x in TRANSIENT_HINTS)

def retry(function,label,attempts=3,delays=(5,30),sleep=time.sleep):
    for number in range(1,attempts+1):
        try: return function()
        except Exception as exc:
            if number>=attempts or not transient(exc): raise
            wait=delays[min(number-1,len(delays)-1)]
            print(f'{label} temporary failure: {exc}',flush=True)
            stage(f'{label} could not connect. Retrying automatically in {wait}s (attempt {number+1} of {attempts}). No action needed yet.')
            sleep(wait)

def stage(message, progress=None, eta_seconds=None):
    print(message,flush=True)
    state=p.read(STATE) if STATE.exists() else {}
    state['stage']=message
    if progress is not None:
        state['progress']=max(0,min(100,int(progress)))
        state['progress_updated']=dt.datetime.now().isoformat()
        if eta_seconds is not None:
            state['eta_seconds']=max(0,int(eta_seconds))
        elif state['progress'] > 0:
            started=dt.datetime.fromisoformat(state.get('started',dt.datetime.now().isoformat()))
            elapsed=(dt.datetime.now()-started).total_seconds()
            state['eta_seconds']=max(0,int(elapsed*(100-state['progress'])/state['progress']))
    p.write(STATE,state)

def execute(request):
    # Parent writes the state before this worker begins updating it.
    for _ in range(100):
        if STATE.exists() and p.read(STATE).get('pid')==os.getpid(): break
        time.sleep(.05)
    spec=p.read(request); data=spec['payload']; action=spec['action']
    try:
        if action=='update':
            with p.lock(): update()
            return
        with p.lock():
            if action=='scout':
                import scouting
                stage('Searching recent events and selected topics'); result=retry(scouting.discover_broad,'Search')
                for warning in result.get('warnings',[]): print('Discovery warning: '+warning,flush=True)
                stage('Ranking sources'); retry(scouting.refresh,'Ranking')
            elif action=='rescreen':
                import scouting
                stage('Rechecking saved videos with current music and language filters')
                retry(scouting.refresh,'Recheck')
            elif action=='sync_history':
                import studio
                stage('Reading exact publication dates from YouTube')
                count=retry(studio.sync_publication_dates,'Date sync')
                print(f'Updated {count} publication timestamps.',flush=True)
            elif action=='import':
                import preparation as prep
                stage('Importing source for visual selection',5)
                import_source(data['url'],data.get('clearance',''),data.get('title',''))
                stage('Source imported — ready for a visual cut',100,0)
            elif action=='prepare':
                import preparation as prep
                import editorial
                import studio
                stage('Checking the local AI editor',3)
                editorial.require_model(studio.preferences()['editor_model'])
                if data.get('url'):
                    stage('Downloading the video (720p, max 20 minutes)',10); source=import_source(data['url'],data.get('clearance',''),data.get('title','')); path=source['input']; url=source['source_url']
                else: path=data['path']; url=data['source_url']
                stage('Transcribing the short source',35)
                defaults=studio.preferences()
                retry(lambda:prep.prepare(path,url,data.get('count',defaults['count']),
                             data.get('transcription_model',defaults['transcription_model']),data.get('captions',defaults['captions']),
                             'semantic',defaults['editor_model'],progress=lambda n,m: stage(m,n)),'Scene selection')
                stage('Clips are ready to review',100,0)
            elif action=='auto':
                auto_batch()
            elif action=='autopilot':
                import autopilot
                result=autopilot.run(stage)
                state=p.read(STATE); state['stage']=(f"Autopilot: {result.get('published_today',0)} of {result.get('target',0)} clips posted today"
                                                     if result.get('status')!='off' else 'Autopilot is off'); p.write(STATE,state)
            elif action=='visual':
                import uuid
                import preparation as prep
                import studio
                stage('Rendering visual clip — maximum 180 seconds',35)
                job=dict(id='visual-'+uuid.uuid4().hex[:12],input=data['path'],source_url=data['source_url'],
                         start=float(data['start']),end=float(data['end']),title=data['title'],description='',
                         layout='fit',made_for_kids=False,privacy='public',needs_editorial_review=True)
                p.validate(job)
                source_record=Path(job['input']).parent/'source.json'
                if source_record.exists(): job['clearance_reference']=p.read(source_record).get('clearance_reference','')
                defaults=studio.preferences()
                if defaults['captions']:
                    stage('Preparing English subtitles for the selected visual moment')
                    prep.caption_visual(job,defaults['transcription_model'])
                p.write(p.DATA/'jobs'/(job['id']+'.json'),job)
                p.render(job)
            elif action=='publish':
                # Each clip has its own durable receipt, so one blocked clip need not stop the batch.
                failures=[]; failure_details=[]
                for ident in data['ids']:
                    stage('Publishing '+ident)
                    job={}
                    try:
                        job=p.read(p.DATA/'exports'/ident/'job.json')
                        p.upload(job)
                    except Exception as exc:
                        print(f'Publish failed for {ident}: {exc}',flush=True)
                        failures.append(f'{ident}: {exc}')
                        failure_details.append(dict(title=job.get('title',ident),error=str(exc)))
                        state=p.read(STATE); state['failures']=failure_details; p.write(STATE,state)
                if failures: raise RuntimeError(f'{len(failures)} of {len(data["ids"])} clips not published. '+' | '.join(failures))
            else: raise ValueError('Unknown task')
        state=p.read(STATE); state.update(status='complete',stage='Finished'); p.write(STATE,state)
    except Exception as exc:
        traceback.print_exc()
        state=p.read(STATE); state.update(status='failed',error=str(exc)); p.write(STATE,state)

def import_source(url, clearance='', title=''):
    """Download with retries; a video YouTube refuses is remembered so scans stop offering it."""
    import preparation as prep
    try: return retry(lambda:prep.import_video(url,clearance),'Download')
    except ValueError as exc:
        try:
            import scouting
            ident=prep.video_url(url).rsplit('=',1)[-1]
            scouting.mark_unsupported(ident,title,exc)
        except Exception: pass
        raise

FRESH_SCAN_SECONDS=30*60

def fresh_choices(scouting, used):
    """Unused shortlist videos from a scan younger than 30 minutes, so a new round can skip searching."""
    rotation=p.DATA/'discovery-rotation.json'; ranked=p.DATA/'ranked-candidates.json'
    if not (rotation.exists() and ranked.exists()): return []
    try:
        last=dt.datetime.fromisoformat(p.read(rotation)['last_scan'])
        if (dt.datetime.now(dt.timezone.utc)-last).total_seconds()>FRESH_SCAN_SECONDS: return []
        return [x for x in scouting.shortlist(scouting.visible_ranked(p.read(ranked))) if x['url'] not in used]
    except Exception: return []

def auto_batch(limit=3):
    """Scout, pick the best fresh shortlist video and prepare review-ready clips with no clicks in between."""
    import scouting, studio
    import preparation as prep
    defaults=studio.preferences()
    import editorial
    stage('Checking the local AI editor',2)
    editorial.require_model(defaults['editor_model'])
    used=used_sources()
    choices=fresh_choices(scouting,used)
    if choices: stage('Using your scan from the last 30 minutes — no new search needed',8)
    else:
        stage('Searching recent events and selected topics',4)
        result=retry(scouting.discover_broad,'Search')
        for warning in result.get('warnings',[]): print('Discovery warning: '+warning,flush=True)
        stage('Ranking and checking videos can be downloaded',8); ranked=retry(scouting.refresh,'Ranking')
        choices=[x for x in scouting.shortlist(scouting.visible_ranked(ranked)) if x['url'] not in used]
    choices=choices[:limit]
    if not choices: raise ValueError('No new videos meet your saved filters. Widen the date window or lower the view thresholds.')
    errors=[]
    for number,item in enumerate(choices,1):
        try:
            stage(f'Video {number} of {len(choices)}: downloading “{item["title"][:70]}”',10)
            source=import_source(item['url'],defaults.get('clearance',''),item.get('title',''))
            retry(lambda:prep.prepare(source['input'],source['source_url'],defaults['count'],defaults['transcription_model'],
                                      defaults['captions'],'semantic',defaults['editor_model'],progress=lambda n,m: stage(m,n)),'Scene selection')
            stage('Clips are ready to review',100,0); return
        except Exception as exc:
            traceback.print_exc(); errors.append(f"{item['title'][:50]}: {exc}")
            try: scouting.hide_video(item)
            except Exception: pass
            if number<len(choices): stage('That video did not work out — trying the next one automatically',10)
    raise RuntimeError('Auto-run could not prepare any of the top videos — '+' | '.join(errors))

def used_sources():
    urls=set()
    for pattern in ('imports/*/source.json','exports/*/upload.json','exports/*/job.json'):
        for path in (p.DATA).glob(pattern):
            try: urls.add(p.read(path).get('source_url',''))
            except Exception: pass
    urls.discard(''); return urls

def diagnostics():
    text=LOG.read_text(errors='replace')[-24000:] if LOG.exists() else 'No activity logs yet.'
    text=re.sub(r'(?i)(access_token|refresh_token|client_secret|authorization)([\s"\x27:=]+)[^\s,}\n]+',r'\1\2[REDACTED]',text)
    text=re.sub(r'ya29\.[\w.-]+','[REDACTED]',text)
    version=subprocess.run(['git','rev-parse','--short','HEAD'],cwd=p.ROOT,capture_output=True,text=True).stdout.strip()
    return json.dumps(dict(version=version,python=sys.version.split()[0],activity=active()),indent=2)+'\n'+text

PACKAGES=[('streamlit','requirements.txt'),('googleapiclient','requirements.txt'),('google_auth_oauthlib','requirements.txt'),
          ('yt_dlp','requirements-preparation.txt'),('faster_whisper','requirements-preparation.txt')]

def readiness(editor_model=None):
    """Local setup checks. Reports only whether credentials exist, never their contents."""
    import importlib.util
    import shutil
    import editorial
    import studio
    model=editor_model or studio.preferences()['editor_model']
    install='.venv/bin/python -m pip install -r requirements.txt -r requirements-preparation.txt'
    checks=[]
    def check(name,ok,detail,fix='',required=True):
        checks.append(dict(name=name,ok=bool(ok),detail=detail,fix='' if ok else fix,required=required))
    version='.'.join(map(str,sys.version_info[:3]))
    check('Python 3.11+',sys.version_info>=(3,11),'Python '+version,'brew install python@3.12')
    check('Project virtual environment',(p.ROOT/'.venv'/'bin'/'python').exists(),'.venv',
          'python3 -m venv .venv && '+install)
    missing=sorted({req for module,req in PACKAGES if importlib.util.find_spec(module) is None})
    check('Python packages',not missing,'Missing from '+', '.join(missing) if missing else 'Installed',install)
    for tool in ('ffmpeg','ffprobe'):
        path=shutil.which(p.media_tool(tool))
        check(tool.upper() if tool=='ffmpeg' else 'ffprobe',path,path or 'Not found','brew install ffmpeg-full')
    captions=p.caption_capability()
    check('Burned-in English subtitles',captions['supported'],captions['reason'],'brew install ffmpeg-full',required=False)
    try:
        names=editorial.installed_models()
        check('Ollama running',True,editorial.OLLAMA)
        check('Local AI editor model',model in names or model+':latest' in names,model,'ollama pull '+model)
    except Exception:
        check('Ollama running',False,'Not reachable at '+editorial.OLLAMA,'brew install ollama && open -a Ollama  (or: ollama serve)')
        check('Local AI editor model',False,model+' (cannot check while Ollama is stopped)','ollama pull '+model)
    check('YouTube authorization',(p.DATA/'secrets'/'token.json').exists(),'Saved locally' if (p.DATA/'secrets'/'token.json').exists() else 'Not set up',
          '.venv/bin/python pipeline.py auth   (sign in through the browser; never paste tokens anywhere)')
    return checks

def readiness_report(checks):
    lines=[]
    for x in checks:
        mark='OK' if x['ok'] else ('MISSING' if x['required'] else 'OPTIONAL')
        lines.append(f"[{mark:<8}] {x['name']}: {x['detail']}"+(f"\n           Fix: {x['fix']}" if x['fix'] else ''))
    return '\n'.join(lines)

def install():
    import plistlib
    if sys.platform!='darwin': raise RuntimeError('Mac installation must run on your Mac.')
    folder=Path.home()/'Library'/'LaunchAgents'; folder.mkdir(parents=True,exist_ok=True)
    LOG.parent.mkdir(parents=True,exist_ok=True)
    plist=folder/(LABEL+'.plist')
    config=dict(Label=LABEL,ProgramArguments=[str(p.ROOT/'.venv/bin/python'),'-m','streamlit','run',str(p.ROOT/'dashboard.py'),'--server.address','127.0.0.1','--server.port','8501','--server.headless','true','--browser.gatherUsageStats','false'],WorkingDirectory=str(p.ROOT),RunAtLoad=True,KeepAlive=True,StandardOutPath=str(LOG),StandardErrorPath=str(LOG),EnvironmentVariables={'PATH':'/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin'})
    plist.write_bytes(plistlib.dumps(config))
    target=f'gui/{os.getuid()}'
    subprocess.run(['launchctl','bootout',target,str(plist)],capture_output=True)
    subprocess.run(['launchctl','bootstrap',target,str(plist)],check=True)
    # Finder application opens the service dashboard without a visible terminal.
    app=Path.home()/'Applications'/'Viral Moment Clips.app'; app.parent.mkdir(exist_ok=True)
    subprocess.run(['osacompile','-o',str(app),'-e','open location "http://127.0.0.1:8501"'],check=True)
    import urllib.request
    for _ in range(30):
        try:
            urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health',timeout=1)
            break
        except Exception: time.sleep(.5)
    else: raise RuntimeError('Service installed but startup failed. Open '+str(LOG))
    subprocess.run(['open',str(app)],check=True)
    print('Installed. Open ~/Applications/Viral Moment Clips.app. Logs: '+str(LOG))
    if (p.ROOT/'anime_studio').exists():
        try: install_studio(open_page=False)
        except Exception as exc: print('Anime Studio auto-start not set up: '+str(exc)[:200])

STUDIO_LABEL='com.viralmomentclips.studio'
STUDIO_URL='http://127.0.0.1:8765'
STUDIO_PATH='/opt/homebrew/opt/ffmpeg-full/bin:/usr/local/opt/ffmpeg-full/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin'

def studio_agent(root=None, home=None):
    """launchd job that keeps Anime Studio running at login and restarts it if it stops (owner 2026-12-12)."""
    root=Path(root or p.ROOT); home=Path(home or Path.home())
    log=root/'data'/'logs'/'studio.log'
    return dict(Label=STUDIO_LABEL,ProgramArguments=[str(root/'.venv/bin/python'),'-m','anime_studio','serve','--no-browser'],
                WorkingDirectory=str(root),RunAtLoad=True,KeepAlive=True,StandardOutPath=str(log),StandardErrorPath=str(log),
                EnvironmentVariables={'PATH':STUDIO_PATH})

def install_studio(open_page=True):
    import plistlib, urllib.request
    if sys.platform!='darwin': raise RuntimeError('Mac installation must run on your Mac.')
    folder=Path.home()/'Library'/'LaunchAgents'; folder.mkdir(parents=True,exist_ok=True)
    (p.DATA/'logs').mkdir(parents=True,exist_ok=True)
    plist=folder/(STUDIO_LABEL+'.plist')
    plist.write_bytes(plistlib.dumps(studio_agent()))
    target=f'gui/{os.getuid()}'
    subprocess.run(['launchctl','bootout',target,str(plist)],capture_output=True)
    subprocess.run(['launchctl','bootstrap',target,str(plist)],check=True)
    app=Path.home()/'Applications'/'Anime Studio.app'; app.parent.mkdir(exist_ok=True)
    subprocess.run(['osacompile','-o',str(app),'-e',f'open location "{STUDIO_URL}"'],check=True)
    for _ in range(40):
        try:
            urllib.request.urlopen(STUDIO_URL+'/api/state',timeout=1); break
        except Exception: time.sleep(.5)
    else: raise RuntimeError('Anime Studio did not start. See data/logs/studio.log')
    if open_page: subprocess.run(['open',STUDIO_URL],check=False)
    print('Anime Studio now starts by itself at login: '+STUDIO_URL+' (also ~/Applications/Anime Studio.app)')

def run_update_checks():
    stage('Validating update')
    result=subprocess.run([sys.executable,'-m','unittest','discover','-s','tests','-v'],
                          cwd=p.ROOT,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    output=result.stdout or ''
    LOG.parent.mkdir(parents=True,exist_ok=True)
    (LOG.parent/'update-checks.log').write_text(output)
    print(output,flush=True)
    if result.returncode:
        names=[line for line in output.splitlines() if line.startswith(('ERROR:','FAIL:'))]
        detail='; '.join(names) or output[-1500:]
        raise RuntimeError('Update validation failed: '+detail+
                           '. See Activity diagnostics or data/logs/update-checks.log for details.')


def update():
    stage('Checking for updates')
    if not (Path.home()/'Library/LaunchAgents'/(LABEL+'.plist')).exists(): raise RuntimeError('Install the Mac launcher before using Update app.')
    dirty=subprocess.check_output(['git','status','--porcelain','--untracked-files=no'],cwd=p.ROOT,text=True)
    # Local config is intentionally preserved and never overwritten.
    changed=[line[3:] for line in dirty.splitlines() if not line[3:].startswith('config/')]
    if changed: raise RuntimeError('Local code changes detected; update stopped to preserve your work: '+', '.join(changed))
    old=subprocess.check_output(['git','rev-parse','HEAD'],cwd=p.ROOT,text=True).strip()
    subprocess.run(['git','fetch','origin'],cwd=p.ROOT,check=True)
    remote=subprocess.check_output(['git','rev-parse','@{upstream}'],cwd=p.ROOT,text=True).strip()
    if old==remote:
        state=p.read(STATE); state.update(status='complete',stage='Already up to date'); p.write(STATE,state); return
    subprocess.run(['git','merge-base','--is-ancestor',old,remote],cwd=p.ROOT,check=True)
    config={x:x.read_bytes() for x in (p.ROOT/'config').glob('*.json')}
    stash=False
    try:
        if dirty.strip():
            subprocess.run(['git','stash','push','-m','VMC updater local configuration','--','config'],cwd=p.ROOT,check=True); stash=True
        stage('Installing update')
        subprocess.run(['git','merge','--ff-only',remote],cwd=p.ROOT,check=True)
        subprocess.run([sys.executable,'-m','pip','install','-r','requirements.txt','-r','requirements-preparation.txt'],cwd=p.ROOT,check=True)
        if (p.ROOT/'requirements-studio.txt').exists():
            subprocess.run([sys.executable,'-m','pip','install','-r','requirements-studio.txt'],cwd=p.ROOT,check=True)
        run_update_checks()
    except Exception:
        subprocess.run(['git','reset','--hard',old],cwd=p.ROOT,check=True)
        raise
    finally:
        for path,content in config.items(): path.write_bytes(content)
        if stash: print('Original configuration also retained in git stash.',flush=True)
    state=p.read(STATE); state.update(status='complete',stage='Updated; dashboard restarting'); p.write(STATE,state)
    if (p.ROOT/'anime_studio').exists():
        try:
            install_studio(open_page=False)
        except Exception as exc:
            print('Anime Studio auto-start not set up: '+str(exc)[:200],flush=True)
    subprocess.run(['launchctl','kickstart','-k',f'gui/{os.getuid()}/{LABEL}'],check=True)

def autopilot_tick(wait=True, sleep=time.sleep):
    """Hourly launchd entry point. Skips quietly when autopilot is off or another task is running."""
    import autopilot
    if not autopilot.settings()['enabled']: print('Autopilot is off.',flush=True); return 0
    try: start('autopilot')
    except RuntimeError as exc:
        print(f'{dt.datetime.now().isoformat()} autopilot tick skipped: {exc}',flush=True); return 0
    # Stay alive while the worker runs so launchd keeps the Mac awake (caffeinate) until it finishes.
    while wait and active().get('status')=='running': sleep(15)
    state=active()
    print(f"{dt.datetime.now().isoformat()} autopilot tick {state.get('status')}: {state.get('stage') or ''} {state.get('error') or ''}",flush=True)
    return 0


if __name__=='__main__':
    if sys.argv[1]=='install': install()
    elif sys.argv[1]=='install-studio': install_studio()
    elif sys.argv[1]=='task': execute(sys.argv[2])
    elif sys.argv[1]=='autopilot-tick': sys.exit(autopilot_tick())
    elif sys.argv[1]=='install-autopilot':
        import autopilot; autopilot.install()
    elif sys.argv[1]=='uninstall-autopilot':
        import autopilot; autopilot.uninstall()
    elif sys.argv[1]=='copyright-audit':
        # Read-only list of posted clips the current copyright rules would refuse (owner 2026-12-02).
        import autopilot
        report=autopilot.copyright_audit()
        print(f"{report['risky']} of {report['posted']} posted clips come from sources the copyright guard now refuses.")
        for x in report['videos']: print(f"{x['url']}  {x['source'][:30]:<30} {x['reason'][:90]}")
        print('Saved to data/copyright-audit.json. Make these private in YouTube Studio to remove the exposure.')
    elif sys.argv[1]=='health':
        import health; print(health.report_text(int(sys.argv[2]) if len(sys.argv)>2 else 24))
    elif sys.argv[1]=='doctor':
        checks=readiness(); print(readiness_report(checks))
        sys.exit(any(x['required'] and not x['ok'] for x in checks))
