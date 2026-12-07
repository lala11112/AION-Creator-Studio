"""Start one program for the engine and exit at once, so the engine is never the program's parent.

The desktop app ends a stuck engine with `taskkill /T` (the engine and everything it started) and runs it in a
kill-on-close job (lifecycle.py). A Unity editor or OBS the user asked for must survive both: this launcher starts it
outside the job when the job allows it, prints its process id and exits, which leaves the program without a living parent.

Run as `python -m studio.toolstart <cwd or ''> <exe> [args...]`; an engine frozen into one exe runs it as
`<exe> --start-tool ...` (launch.py).
Standard library only.
"""
import subprocess
import sys

DETACHED = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
BREAKAWAY = getattr(subprocess, 'CREATE_BREAKAWAY_FROM_JOB', 0x01000000)


def start(cwd, args):
    """No console, nothing inherited (std handles are NUL, so the launcher's own stdout pipe never reaches the tool)."""
    options = {'cwd': cwd or None, 'stdin': subprocess.DEVNULL, 'stdout': subprocess.DEVNULL, 'stderr': subprocess.DEVNULL,
               'close_fds': True}
    try:
        return subprocess.Popen(args, creationflags=DETACHED | BREAKAWAY, **options)
    except OSError:
        # A job that does not allow breaking away refuses the flag: the tool still starts, inside that job.
        return subprocess.Popen(args, creationflags=DETACHED, **options)


def main(argv):
    if len(argv) < 2:
        return 2
    try:
        process = start(argv[0], argv[1:])
    except OSError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(process.pid)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
