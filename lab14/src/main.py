import argparse
import json
from model_client import Lexical, Cloud
from workflow import ROOT, Sources, analyze

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Учебный SOC. Подготовка черновика без отправки.')
    parser.add_argument('incident')
    parser.add_argument('--baseline', action='store_true')
    args = parser.parse_args()
    model = Lexical() if args.baseline else Cloud()
    answer = analyze({'action': 'analyze', 'id': args.incident}, model, Sources())
    log = ROOT / 'results/demo.jsonl'
    log.parent.mkdir(exist_ok=True)
    with log.open('a', encoding='utf-8') as stream:
        audit = {k:answer[k] for k in ('trace_id','status','reason','events')}
        stream.write(json.dumps(dict(audit, model=model.name), ensure_ascii=False)+'\n')
    print(json.dumps(answer, ensure_ascii=False, indent=2))
