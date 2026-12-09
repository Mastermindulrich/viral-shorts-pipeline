"""python -m anime_studio [serve|demo|make SERIES EPISODE [--publish]|estimate SERIES EPISODE]"""
import argparse
import json
import platform
import subprocess
import threading

from . import jobs, produce, server, store

SAMPLE_SCRIPT = """SCÈNE 1 – Yopougon, rue animée au lever du soleil
Les gbakas klaxonnent, les vendeuses installent leurs étals d'attiéké. Koffi, 19 ans, court avec son sac à dos.
KOFFI (essoufflé): Ah, c'est pas aujourd'hui je vais rater le gbaka hein !
AWA (riant): Koffi ! Toujours en retard, mon frère. Tu dors trop.
KOFFI: Awa, laisse ça. Aujourd'hui c'est le grand jour, le concours de danse au Plateau.

SCÈNE 2 – Plateau, parvis devant les tours, midi
La foule se rassemble. Le soleil tape fort sur les tours de verre.
NARRATEUR: Au Plateau, tout le monde rêve grand. Mais personne ne rêve plus grand que Koffi.
AWA: Regarde la foule ! On va gâter le coin aujourd'hui !
Koffi saute sur la scène et danse un coupé-décalé explosif, la foule crie.
KOFFI: Abidjan, vous êtes prêts ?!

SCÈNE 3 – Lagune Ébrié au coucher du soleil
Koffi et Awa sont assis au bord de l'eau, les lumières de la ville s'allument.
AWA (douce): Tu as vu ? Tout le monde parlait de toi.
KOFFI: Demain, on fait encore mieux. C'est ça Babi.
"""


def demo(publish=False):
    series = next((s for s in store.list_series() if s['title'] == 'Babi Stories (démo)'), None) or \
        store.create_series('Babi Stories (démo)', logline='La vie, les rêves et les galères de jeunes Abidjanais.')
    episode = store.create_episode(series['id'], 'Le grand jour', SAMPLE_SCRIPT)
    print(f'Making {series["id"]}/{episode["id"]} ...', flush=True)
    result = jobs.run(series['id'], episode['id'], 'make', {'minutes': 2, 'publish': publish}, wait=True)
    episode = store.get_episode(series['id'], episode['id'])
    print(json.dumps({'job': result, 'render': episode.get('render'), 'spend': episode.get('spend')}, indent=2, ensure_ascii=False))
    return series, episode


def main(argv=None):
    parser = argparse.ArgumentParser(prog='anime_studio')
    sub = parser.add_subparsers(dest='command')
    serve = sub.add_parser('serve')
    serve.add_argument('--port', type=int, default=8765)
    serve.add_argument('--no-browser', action='store_true')
    d = sub.add_parser('demo')
    d.add_argument('--publish', action='store_true')
    make = sub.add_parser('make')
    make.add_argument('series')
    make.add_argument('episode')
    make.add_argument('--publish', action='store_true')
    make.add_argument('--minutes', type=int, default=10)
    est = sub.add_parser('estimate')
    est.add_argument('series')
    est.add_argument('episode')
    args = parser.parse_args(argv)
    if args.command == 'demo':
        demo(args.publish)
    elif args.command == 'make':
        print(json.dumps(jobs.run(args.series, args.episode, 'make', {'publish': args.publish, 'minutes': args.minutes}, wait=True), indent=2))
    elif args.command == 'estimate':
        print(json.dumps(produce.estimate(store.get_series(args.series), store.get_episode(args.series, args.episode)), indent=2))
    else:
        port = getattr(args, 'port', 8765)
        if not getattr(args, 'no_browser', False) and platform.system() == 'Darwin':
            threading.Timer(1.0, lambda: subprocess.run(['open', f'http://127.0.0.1:{port}'])).start()
        server.serve(port)


if __name__ == '__main__':
    main()
