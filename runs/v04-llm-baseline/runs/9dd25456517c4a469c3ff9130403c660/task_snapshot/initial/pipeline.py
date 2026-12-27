"""Execute only validated local modules, then persist traceable scientific products."""
import csv
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from src.clean import clean
from src.model import solve

root=Path(__file__).resolve().parent
config=json.loads((root/'config.json').read_text())
rows,quality=clean(config)
model,report,metrics=solve(rows,config)
out=root/'output'
if out.exists():
    shutil.rmtree(out)
out.mkdir()
def save(name,obj):
    (out/name).write_text(json.dumps(obj,allow_nan=False,sort_keys=True)+'\n')
def table(name,rows):
    if not rows:
        raise ValueError('empty scientific result')
    with (out/name).open('w',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader();writer.writerows(rows)
table('cleaned.csv',rows)
table('report.csv',report)
save('model.json',model);save('quality.json',quality);save('metrics.json',metrics)
(out/'submitted_src').mkdir()
for name in ('clean.py','model.py'):
    shutil.copyfile(root/'src'/name,out/'submitted_src'/name)
print(json.dumps({'rows':len(rows),'scenario':config['scenario']}))
