"""Reject altered handshakes using a real complete replay result as baseline."""
import copy,json,sys,uuid
from pathlib import Path
from verify import verify

if len(sys.argv)!=2:
    raise ValueError('Usage: python -B test_verify.py REAL_RESULTS_JSON')
baseline=Path(sys.argv[1]).resolve(strict=True)
if verify(baseline)!=48:
    raise ValueError('Incomplete real baseline')
original=json.loads(baseline.read_text(encoding='utf-8'))
work=Path(__file__).resolve().parent/'.verify-regression-work'/uuid.uuid4().hex
work.mkdir(parents=True,exist_ok=False)

def reject(name,mutate,error_message):
    for index in range(len(original['sessions'])):
        changed=copy.deepcopy(original)
        mutate(changed['sessions'][index]['traffic'])
        negative=work/(name+'-'+str(index)+'.json')
        negative.write_text(json.dumps(changed,ensure_ascii=False),encoding='utf-8')
        try:
            verify(negative)
        except ValueError as error:
            if str(error)!=error_message:raise
        else:
            raise ValueError('Verifier accepted '+name+' in session '+str(index))

def reorder(traffic):
    traffic[1],traffic[2]=traffic[2],traffic[1]

def notification_request(traffic):
    index=next(i for i,r in enumerate(traffic) if r['direction']=='sent' and r['message']['method']=='notifications/initialized')
    traffic[index]['message']['id']=9999
    traffic.insert(index+1,{'direction':'received','message':{'jsonrpc':'2.0','id':9999,'result':{}}})

def missing_request_id(traffic):
    del traffic[0]['message']['id']

def response_method(traffic):
    traffic[1]['message']['method']='initialize'

def ambiguous_response(traffic):
    message=traffic[1]['message']
    message['result' if 'error' in message else 'error']={}

reject('initialize-before-response',reorder,'Handshake/call response ordering mismatch')
reject('initialized-with-id-and-reply',notification_request,'Invalid initialized notification envelope')
reject('missing-request-id',missing_request_id,'Invalid request envelope')
reject('response-with-method',response_method,'Invalid response envelope')
reject('response-with-result-and-error',ambiguous_response,'Invalid response envelope')
print(json.dumps({'passed':True,'real_baseline_comparisons':48,'altered_handshake_cases_rejected':20}))
