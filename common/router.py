"""Общий клиент двух лабораторных. Ключ передаётся только OpenRouter."""
import json
import os
from pathlib import Path
from time import monotonic
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.error import URLError, HTTPError

ROOT = Path(__file__).resolve().parents[1]
LIQUID = 'liquid/lfm-3-1.7b:free'
LIGHTNING = 'nvidia/nemotron-3.5-lightning:free'
GEMMA = 'google/gemma-4-31b-it:free'
NEMOTRON = 'nvidia/nemotron-3.5-super-vl:free'
ENDPOINT = 'https://openrouter.ai/api/v1/chat/completions'


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def token(directory):
    if os.getenv('LLM_API_KEY'):
        return os.environ['LLM_API_KEY']
    for path in (directory/'.env', ROOT/'lab12/.env'):
        if path.is_file():
            for line in path.read_text().splitlines():
                if line.startswith('LLM_API_KEY='):
                    return line.split('=',1)[1].strip().strip('"').strip("'")
    raise SystemExit('Нужен LLM_API_KEY в окружении или .env лабораторной')


def chat(directory, model, messages, limit=900):
    if model not in (GEMMA, NEMOTRON, LIQUID, LIGHTNING):
        raise ValueError('Модель отсутствует в списке')
    payload = dict(model=model, messages=messages, temperature=0, max_tokens=limit,
                   reasoning={'effort':'none'})
    if model == LIQUID:
        payload.pop("reasoning")
    request = Request(ENDPOINT, data=json.dumps(payload).encode(),
                      headers={'Authorization':'Bearer '+token(directory),
                               'Content-Type':'application/json'})
    started = monotonic()
    try:
        with build_opener(NoRedirect).open(request,timeout=40) as f:
            data = json.load(f)
    except HTTPError as exc:
        raise RuntimeError(f'HTTP {exc.code}') from None
    except (TimeoutError, URLError, OSError, ValueError):
        raise RuntimeError('network_error') from None
    choices = data.get('choices') or []
    if not choices or not choices[0].get('message',{}).get('content'):
        raise RuntimeError('empty_response')
    answer = choices[0]['message']['content']
    usage = data.get('usage',{})
    meta = dict(model=data.get('model'),provider=data.get('provider'),id=data.get('id'),
                finish=choices[0].get('finish_reason'),seconds=round(monotonic()-started,3),
                **{k:usage.get(k) for k in ('prompt_tokens','completion_tokens','total_tokens','cost')})
    return answer,meta
