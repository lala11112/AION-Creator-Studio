"""What a voice is given to read: the script line, with the words a Korean voice trips over written as they sound.

A line is written for the eye ("3D 모델을 fal.ai로 만들어요") and the captions keep it that way. Read as it stands, a
Korean TTS voice spells such words out oddly or changes accent in the middle of the sentence (heard in the real run
of 2026-12-09), so only the text sent to the voice is changed:

  - words this app's scripts keep using, by a table (3D, AI, fal.ai, Unity, Claude ...)
  - any other short word in capitals that has no vowel, letter by letter (HP, NPC, FPS): with a vowel it may be a
    word (WIN, MAX) and is left to the voice

Everything else, other English words included, is left as written.
"""
import re

# Keys are lower-case; the longest match wins ("fal.ai" before "ai").
WORDS = {
    'fal.ai': '팔 에이아이', 'fal': '팔', '3d': '쓰리디', '2d': '투디', 'ai': '에이아이', 'ui': '유아이', 'hud': '허드',
    'api': '에이피아이', 'ok': '오케이', 'pro': '프로', 'unity': '유니티', 'claude code': '클로드 코드', 'claude': '클로드',
    'codex': '코덱스', 'gemini': '제미나이', 'youtube': '유튜브', 'shorts': '쇼츠',
}
LETTERS = {'B': '비', 'C': '씨', 'D': '디', 'F': '에프', 'G': '지', 'H': '에이치', 'J': '제이', 'K': '케이', 'L': '엘', 'M': '엠',
           'N': '엔', 'P': '피', 'Q': '큐', 'R': '알', 'S': '에스', 'T': '티', 'V': '브이', 'W': '더블유', 'X': '엑스',
           'Z': '제트'}   # no Y: MY, SKY and TRY are words
EDGE = r'(?<![A-Za-z0-9]){}(?![A-Za-z0-9])'
KNOWN = re.compile(EDGE.format('(' + '|'.join(re.escape(word) for word in sorted(WORDS, key=len, reverse=True)) + ')'), re.I)
INITIALS = re.compile(EDGE.format('([' + ''.join(LETTERS) + ']{2,5})'))


def spoken(text):
    """The line as a Korean voice should read it. A line without such words comes back as it is."""
    if not isinstance(text, str) or not re.search('[A-Za-z]', text):
        return text
    text = KNOWN.sub(lambda found: WORDS[found.group(1).lower()], text)
    return INITIALS.sub(lambda found: ''.join(LETTERS[letter] for letter in found.group(1)), text)
