"""PreToolUse hook of the Gemini (Antigravity CLI) work folder: every tool call is refused.

The AI choice asks Gemini for text only. The work folder's agent has no tools; this hook is the second lock.
Standard library only: it runs as `python agy_deny.py` with the tool call as JSON on stdin.
The packaged engine runs it as `AionBackend.exe --agy-deny` (launch.py).
"""
import json
import sys


def main():
    try:
        json.load(sys.stdin)
    except ValueError:
        pass  # refused all the same
    print(json.dumps({'decision': 'deny', 'reason': 'AION asks for text only: every tool is blocked.'}))


if __name__ == '__main__':
    main()
