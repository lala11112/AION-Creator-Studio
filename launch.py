"""Start one local Creator Studio instance on an available loopback port."""
import sys


def main():
    # The three forms below are for an engine frozen into one exe (sys.frozen), written here as "the packaged engine".
    # The shipped engine is not frozen since 0.3.1: it is Python with this source beside it (tools/build_engine.py),
    # and starts these helpers the way a source checkout does.
    # The packaged engine runs a simple game as its own child: no lock, no server, and nothing the dev runner
    # (-m studio.pygame_runner) does not load either (the runner's guard lets a game import only what is already loaded;
    # its environment has no home folder). So every other import of this file comes after this branch.
    if sys.argv[1:2] == ['--pyrunner']:
        from studio.pygame_runner import main as run_game
        return run_game(sys.argv[2:])
    # The packaged engine's form of the Gemini work folder's deny hook (studio/agy_deny.py is not a file there).
    if sys.argv[1:2] == ['--agy-deny']:
        from studio.agy_deny import main as deny
        deny()
        return 0
    # The packaged engine's form of the tool launcher (python -m studio.toolstart): starts Unity or OBS and exits.
    if sys.argv[1:2] == ['--start-tool']:
        from studio.toolstart import main as start_tool
        return start_tool(sys.argv[2:])
    import argparse
    from pathlib import Path
    from studio.instance import InstanceLock
    parser = argparse.ArgumentParser(description='AION Creator Studio — local mentoring demo')
    parser.add_argument('--data-dir', type=Path, help='App-owned projects and settings folder')
    parser.add_argument('--media-config', type=Path, help='Existing local media toolchain JSON')
    parser.add_argument('--port', type=int, default=0, help='Default: an available loopback port')
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--session-file', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--owner-token', help=argparse.SUPPRESS)
    parser.add_argument('--watch-stdin', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--parent-pid', type=int, help=argparse.SUPPRESS)
    parser.add_argument('--check', action='store_true', help='Check local installation without launching a server')
    args = parser.parse_args()
    if args.watch_stdin:
        from studio.lifecycle import own_process_tree
        own_process_tree()
    if sys.version_info < (3, 11):
        parser.error('Python 3.11 or newer is required.')
    app_root = Path(__file__).resolve().parent
    data_root = args.data_dir or app_root.parent / '.runtime' / 'demo-data'
    try:
        with InstanceLock(data_root):
            return run(args, app_root, data_root)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1


def run(args, app_root, data_root):
    import json
    import os
    import threading
    import webbrowser
    from studio.server import Studio, make_server
    from studio.store import atomic_json
    studio = Studio(data_root, media_config=args.media_config)
    if args.check:
        # Read-only service readiness (Codex uses its normal account protocol).
        report = studio.bootstrap()
        report['installation'] = {'webBuilt': (app_root / 'web/dist/index.html').is_file(), 'python': sys.version.split()[0], 'dataDirectory': str(data_root)}
        print(json.dumps(report, ensure_ascii=False, indent=2))
        studio.jobs.shutdown()
        return 0 if report['installation']['webBuilt'] and report['capabilities']['media']['available'] else 1
    if not (app_root / 'web/dist/index.html').is_file():
        print('Build the interface first: run setup.cmd in this folder.', file=sys.stderr)
        studio.jobs.shutdown()
        return 1
    server = make_server(studio, args.port)
    if args.parent_pid:
        from studio.lifecycle import watch_owner
        watch_owner(args.parent_pid, server.shutdown)
    url = f'http://127.0.0.1:{server.server_port}/?token={server.launch_token}'
    if args.session_file:
        atomic_json(args.session_file.resolve(), {'pid': os.getpid(), 'url': url, 'port': server.server_port, 'dataDirectory': str(data_root.resolve()), 'ownerToken':args.owner_token})
    if args.watch_stdin:
        from studio.lifecycle import watch_stdin
        watch_stdin(server.shutdown)
    print('AION Creator Studio', flush=True)
    print(url, flush=True)
    print('Keep this window open. Press Ctrl+C to close this instance.', flush=True)
    if not args.no_browser:
        threading.Timer(.35, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever(poll_interval=.3)
    except KeyboardInterrupt:
        print('\nClosing this Creator Studio instance...', flush=True)
    finally:
        server.server_close()
        studio.jobs.shutdown()
        if args.session_file:
            args.session_file.unlink(missing_ok=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
