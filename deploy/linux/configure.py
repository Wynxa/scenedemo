"""Create private local settings and a portable CPU/CUDA profile; preserve existing secrets."""
import argparse
import json
from pathlib import Path
import secrets
import shutil

ROOT=Path(__file__).resolve().parents[2]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--device',choices=['cuda','cpu'],default='cuda')
    args=p.parse_args()
    for name in ['var','backend/instance','backend/uploads','backend/checkpoints','backend/engine','backend/logs','backend/tmp']:
        (ROOT/name).mkdir(parents=True,exist_ok=True)
    cfg=ROOT/'backend/instance/algorithm_runtime.json'
    if not cfg.exists():
        example=ROOT/'backend/instance/algorithm_runtime.example.json'
        shutil.copyfile(example,cfg)
        print('Created backend/instance/algorithm_runtime.json from the portable example.')
    data=json.loads(cfg.read_text(encoding='utf-8'))
    for section in ['detector','scene_graph','hazard_reasoning']:
        data[section]['runtime_config']['device']=args.device
    cfg.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    env=ROOT/'backend/.env'
    if not env.exists():
        env.write_text('\n'.join([
            'FLASK_ENV=production',
            'DATABASE_URL=sqlite:///'+(ROOT/'backend/instance/scenedemo.sqlite').as_posix(),
            'SECRET_KEY='+secrets.token_hex(32),
            'JWT_SECRET_KEY='+secrets.token_hex(32),
            'REDIS_URL=redis://127.0.0.1:6379/0',
            'RULE_EXTRACTION_URL=http://127.0.0.1:5100',
            'RULE_EXTRACTION_DEVICE=cpu',
            'INFERENCE_WORKERS=1','INFERENCE_QUEUE_SIZE=8',
            'HF_HUB_OFFLINE=1','TRANSFORMERS_OFFLINE=1',
            'OMP_NUM_THREADS=4','MKL_NUM_THREADS=4',
            'FRONTEND_HOST=0.0.0.0','FRONTEND_PORT=8080','',
        ]),encoding='utf-8')
        env.chmod(0o600)
        print('Created backend/.env with fresh secrets and an empty SQLite database location.')
    else:
        print('Preserved existing backend/.env. Check DATABASE_URL after moving this directory.')
    print('Visual models device:',args.device,'; NER uses RULE_EXTRACTION_DEVICE from backend/.env.')

if __name__=='__main__':main()
