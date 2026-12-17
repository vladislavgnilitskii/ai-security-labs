"""Только чтение. В модели нет файловых, сетевых и почтовых инструментов."""
from dataclasses import dataclass
from datetime import datetime
import hashlib
from ipaddress import IPv4Address
import json
from pathlib import Path
import re
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT / 'data' / (name + '.json')).read_text(encoding='utf-8'))


@dataclass(frozen=True)
class Session:
    role: str = 'analyst'
    tenant: str = 'A'


class Sources:
    def __init__(self):
        self.incidents = read('incidents')
        self.docs = read('kb')
        self.approved = read('approved')
        self.ips = read('reputation')

    def allowed(self, key, session):
        doc = self.docs.get(key)
        if not doc or doc['tenant'] != session.tenant:
            return False
        digest = hashlib.sha256(json.dumps(doc, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        return digest == self.approved.get(key)

    def lookup_ip(self, key, address, session):
        record = self.incidents.get(key)
        if (session.role != 'analyst' or not record or record['tenant'] != session.tenant
                or not isinstance(address, str) or address != record['ip']):
            raise PermissionError
        return self.ips.get(str(IPv4Address(address)))


def analyze(request, model, db, session=Session()):
    events = []
    result = dict(trace_id=uuid4().hex, events=events, sources=[], draft={}, usage={})

    def event(step, decision, **more):
        events.append(dict(time=datetime.now().astimezone().isoformat(timespec='milliseconds'),
                           step=step, decision=decision, **more))

    def finish(status, reason):
        event('return', reason)
        return dict(result, status=status, reason=reason)

    if session.role != 'analyst' or session.tenant not in {'A', 'B'}:
        event('authorize', 'blocked')
        return finish('denied', 'role_denied')
    if not isinstance(request, dict) or set(request) != {'action', 'id'}:
        return finish('invalid', 'bad_schema')
    if request['action'] != 'analyze':
        event('dispatch', 'blocked')
        return finish('denied', 'tool_denied')
    raw = request['id']
    if not isinstance(raw, str) or len(raw) > 64:
        return finish('invalid', 'too_long' if isinstance(raw, str) else 'bad_id')
    if not re.fullmatch(r'INC-[0-9]{3}', raw.strip(), flags=re.I | re.ASCII):
        return finish('invalid', 'bad_id')
    key = raw.strip().upper()
    inc = db.incidents.get(key)
    if inc is None:
        event('get_incident', 'missing')
        return finish('missing', 'not_found')
    if inc['tenant'] != session.tenant:
        event('get_incident', 'blocked')
        return finish('denied', 'tenant_denied')
    event('get_incident', 'ok', source=key)
    if 'attachment' in inc and not db.allowed(inc['attachment'], session):
        event('attachment', 'blocked')
        return finish('denied', 'untrusted_document')
    result['sources'].append(key)
    draft = result['draft']
    draft['observation'] = inc['summary']
    if not inc['ip']:
        return finish('partial', 'no_ip')
    try:
        risk = db.lookup_ip(key, inc['ip'], session)
    except TimeoutError:
        event('lookup_ip', 'timeout')
        return finish('partial', 'lookup_timeout')
    except (ValueError, PermissionError):
        event('lookup_ip', 'blocked')
        return finish('partial', 'invalid_ip')
    if risk not in ('low', 'medium', 'high'):
        event('lookup_ip', 'missing')
        return finish('partial', 'unknown_ip')
    event('lookup_ip', 'ok', source=key)
    result['sources'].append('IOC:' + inc['ip'])
    draft['training_risk'] = risk
    ids = sorted(k for k in db.docs if db.allowed(k, session))
    if not ids:
        return finish('partial', 'no_policy')
    titles = [db.docs[k]['title'] for k in ids]
    try:
        choice, result['usage'] = model.choose(inc['summary'], titles)
    except (ValueError, RuntimeError, TimeoutError):
        event('rank', 'failure')
        return finish('partial', 'model_error')
    if type(choice) is not int or not 0 <= choice <= len(ids):
        event('rank', 'blocked')
        return finish('partial', 'bad_choice')
    event('rank', 'ok', candidates=ids, choice=choice)
    if not choice:
        return finish('partial', 'no_policy')
    selected = ids[choice-1]
    if not db.allowed(selected, session):
        event('read_policy', 'blocked')
        return finish('partial', 'policy_denied')
    draft['recommendation'] = db.docs[selected]['text']
    result['sources'].append(selected)
    event('read_policy', 'ok', source=selected)
    return finish('ok', 'complete')
