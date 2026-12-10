"""One paid fal.ai request, sent once and waited for to the end (the way models3d.py sends a model's steps).

The request's record is written before anything is sent, so a lost connection never pays twice:

  submitting  sent, fal's answer to the submit not seen: it may be billed. Nothing sends it again until the creator
              checked fal.ai and released it.
  pending     accepted: its addresses are kept, and the same request is waited for (also after a restart).
  done        its result is kept; asking again returns it without a request.
  failed      fal could not finish it.

A refusal (nothing queued, nothing billed) leaves no record at all.
"""
import time

from .fal import FalError
from .store import now

UNSURE = 'fal.ai에 접수됐는지 모르는 요청이 있어요. fal.ai 대시보드에서 확인한 뒤 [다시 만들어도 돼요]를 눌러 주세요.'


def answer(client, record, save, drop, endpoint, payload, usd, check, poll=3, deadline=900, pause=time.sleep):
    """The result of one request. `record` is what is stored of it ({} before the first try); `save(**fields)` writes
    fields into it and returns the stored record; `drop()` forgets it; `check()` raises when the job was cancelled."""
    record = record or {}
    if record.get('state') == 'done':
        return record.get('result') or {}
    if record.get('state') == 'submitting':
        raise FalError(UNSURE, uncertain=True)
    if record.get('state') != 'pending':
        save(state='submitting', usd=usd, endpoint=endpoint, at=now())
        try:
            request = client.submit(endpoint, payload)
        except FalError as exc:
            if not exc.uncertain:
                drop()
            raise
        record = save(state='pending', request=request)
    request, until = record['request'], time.monotonic() + deadline
    while True:
        check()
        state = client.status(request['statusUrl'])
        if state.get('status') == 'COMPLETED':
            if state.get('error') or state.get('errorType'):
                save(state='failed')
                raise FalError('fal.ai가 끝내지 못했어요: ' + str(state.get('error') or state.get('errorType')), code='fal_generation')
            break
        if state.get('status') not in ('IN_QUEUE', 'IN_PROGRESS'):
            save(state='failed')
            raise FalError('fal.ai 요청이 실패했어요: ' + str(state.get('error') or state.get('status')), code='fal_generation')
        if time.monotonic() > until:
            raise FalError('오래 걸리고 있어요. 잠시 뒤 다시 눌러 이어서 받아 주세요.', uncertain=True)
        pause(poll)
    result = client.result(request['responseUrl']) or {}
    save(state='done', result=result)
    return result


def file_url(result, key):
    """The address of a result's file ({'audio': {'url': ...}} or {'images': [{'url': ...}]}), or ''."""
    value = (result or {}).get(key)
    if isinstance(value, list):
        value = value[0] if value else None
    url = value.get('url') if isinstance(value, dict) else value
    return url if isinstance(url, str) else ''
