import copy,json,sys,uuid
from pathlib import Path
from verify import verify
if len(sys.argv)!=2:raise ValueError('Supply the actual replay report')
p=Path(sys.argv[1]);verify(p);baseline=json.loads(p.read_text(encoding='utf-8'));work=Path(__file__).resolve().parent/'.regression-work'/uuid.uuid4().hex;work.mkdir(parents=True)
def wrong_matching(r):
    c=r['contexts'][0];row=c['comparisons'][0];row['expected']='owned wrong';row['actual']['content']='owned wrong';row['serialized']['kwargs']['content']='owned wrong';c['hooks'][1]['request']['result'][0]='owned wrong'
def schema_missing(r):
    c=r['contexts'][0];c['native_discovery']['tools'][0].pop('inputSchema');c['converted_tools'][0]['schema']={}
mutations=[('empty',lambda r:r.update(contexts=[])),('incomplete',lambda r:r['contexts'].pop()),('matching-wrong-reference',wrong_matching),('schema-missing',schema_missing),('close-false',lambda r:r['contexts'][0].update(adapter_close_completed=False)),('wrong-status',lambda r:r['contexts'][0]['comparisons'][0]['actual'].update(status='error')),('missing-hook',lambda r:r['contexts'][0]['hooks'].pop()),('model-call',lambda r:r.update(model_calls=1)),('wrong-native',lambda r:r.update(native_sha256='0'*64)),('wrong-serialized-id',lambda r:r['contexts'][0]['comparisons'][0]['serialized']['kwargs'].update(tool_call_id='owned wrong'))]
for name,mutate in mutations:
    changed=copy.deepcopy(baseline);mutate(changed);path=work/(name+'.json');path.write_text(json.dumps(changed),encoding='utf-8')
    try:verify(path)
    except ValueError:pass
    else:raise ValueError('Accepted '+name)
for name,raw in [('duplicate-key',json.dumps(baseline).replace('"passed": true','"passed": false, "passed": true',1)),('nonfinite',json.dumps({**baseline,'owned_extra':float('nan')}))]:
    path=work/(name+'.json');path.write_text(raw,encoding='utf-8')
    try:verify(path)
    except ValueError:pass
    else:raise ValueError('Accepted '+name)
print(json.dumps({'passed':True,'actual_baseline_references':48,'negative_cases_rejected':12,'SDK_or_model_executed':False}))
