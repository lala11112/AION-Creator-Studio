"""One paid fal.ai image-to-video check, into a QA folder, using the key the app already stored.

Not run by the build or the test suite. It refuses to start without --confirm-paid, refuses the
real demo data folder, and refuses any folder whose name does not start with "qa". It makes at
most one generation request (no retries, no resubmission) and prints the request id, the
estimated cost and the saved asset path. The API key is read only through the app's own
FalKeyStore (Windows DPAPI) and is never printed.

Example (from the app folder, after connecting fal.ai in AION's AI connection settings):
  .venv\\Scripts\\python.exe verify_fal_video.py --data-dir ..\\.runtime\\qa-20261030-fal --confirm-paid
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from studio import fal  # noqa: E402
from studio.media import MediaEngine  # noqa: E402
from studio.store import DEFAULT_SCENE, ProjectStore, uid  # noqa: E402


def make_storyboard(path: Path):
    from PIL import Image, ImageDraw
    image = Image.new('RGB', (1280, 720), (24, 40, 60))
    draw = ImageDraw.Draw(image)
    draw.rectangle((420, 200, 860, 520), outline=(255, 119, 104), width=8)
    draw.text((450, 340), 'QA STORYBOARD', fill=(237, 241, 247))
    image.save(path, 'PNG')


def main(argv=None):
    parser = argparse.ArgumentParser(description='One paid fal.ai video check into a QA folder.')
    parser.add_argument('--data-dir', required=True, type=Path, help='QA data folder whose name starts with "qa"')
    parser.add_argument('--confirm-paid', action='store_true', help='Required. Acknowledges that one paid request will be sent.')
    parser.add_argument('--model', default='fast', choices=sorted(fal.MODELS), help='fast = H3 Max Turbo (default)')
    parser.add_argument('--resolution', default='480P', choices=fal.RESOLUTIONS, help='480P keeps the approved ~$0.08 estimate')
    parser.add_argument('--seconds', default=5, type=int, choices=fal.DURATIONS)
    args = parser.parse_args(argv)

    if not args.confirm_paid:
        print('Refused: this makes one paid fal.ai request. Add --confirm-paid to proceed.', file=sys.stderr)
        return 2
    data_dir = args.data_dir.resolve()
    demo = (ROOT.parent / '.runtime' / 'demo-data').resolve()
    if data_dir == demo or data_dir.is_relative_to(demo) or not data_dir.name.lower().startswith('qa'):
        print('Refused: use a QA data folder whose name starts with "qa". The demo data is never touched.', file=sys.stderr)
        return 2

    service = fal.FalVideoService(data_dir)
    if not service.keys.status()['connected']:
        print('Refused: fal.ai is not connected in this data folder. Connect it in AION settings first.', file=sys.stderr)
        return 3

    store = ProjectStore(data_dir)
    project = store.create('QA fal.ai 영상 확인', 'script')
    board = data_dir / f'qa-storyboard-{uid()}.png'
    make_storyboard(board)
    asset, _ = store.import_asset(project['id'], board, {'generated': False, 'qa': True})
    scene = {**DEFAULT_SCENE, 'id': uid(), 'title': 'QA 장면', 'imageAssetId': asset['id'], 'description': 'QA 콘티 장면'}
    store.mutate(project['id'], lambda p: p.update(scenes=[scene]))

    estimate = fal.estimate_usd(args.model, args.resolution if fal.MODELS[args.model]['kind'] == 'minimax' else None,
                                args.seconds, dt.date.today())
    print(f'Model: {fal.MODELS[args.model]["endpoint"]} · {args.resolution if fal.MODELS[args.model]["kind"] == "minimax" else "-"} · {args.seconds}s')
    print(f'Estimated cost: ${estimate:.4f} (as of {fal.PRICE_AS_OF})')
    record = service.prepare(store, project['id'], {
        'model': args.model, 'resolution': args.resolution if fal.MODELS[args.model]['kind'] == 'minimax' else None,
        'durationSec': args.seconds, 'prompt': 'A calm camera push-in on the QA storyboard frame.',
        'estimatedUsd': estimate, 'sceneId': scene['id'], 'imageAssetId': asset['id'], 'boardId': None,
    }, today=dt.date.today())
    # Exactly one run: no retry loop and no resubmission path is reachable from here.
    result = service.run_generation(store, MediaEngine(), project['id'], record['id'],
                                    lambda fraction, message: print(f'  {int(fraction * 100):3d}% {message}', flush=True),
                                    threading.Event())
    final = service.record(store, project['id'], record['id'])
    saved = next(a for a in store.get(project['id'])['assets'] if a['id'] == result['assetId'])
    print(f'State: {final["state"]}')
    print(f'Request id: {final.get("requestId")}')
    print(f'Estimated cost recorded: ${final.get("estimatedUsd")}')
    print(f'Asset: {store.resolve_asset(project["id"], saved["id"])}')
    print(f'Project folder: {store.project_dir(project["id"])}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
