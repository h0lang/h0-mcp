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

def reject(name,mutate,error_message,whole_session=False,discovery_only=False):
    rejected=0
    for index in range(len(original['sessions'])):
        if discovery_only and not original['sessions'][index]['protocol_version_discovery']:continue
        changed=copy.deepcopy(original)
        session=changed['sessions'][index]
        mutate(session if whole_session else session['traffic'])
        negative=work/(name+'-'+str(index)+'.json')
        negative.write_text(json.dumps(changed,ensure_ascii=False),encoding='utf-8')
        try:
            verify(negative)
        except ValueError as error:
            if str(error)!=error_message:raise
            rejected+=1
        else:
            raise ValueError('Verifier accepted '+name+' in session '+str(index))
    return rejected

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

def invalid_flag(session,value,wire):
    if wire:
        traffic=session['traffic']
        call=next(r['message'] for r in traffic if r['direction']=='sent' and r['message']['method']=='tools/call')
        reply=next(r['message'] for r in traffic if r['direction']=='received' and r['message']['id']==call['id'])
        reply['result']['isError']=value
    session['comparisons'][0]['actual']['isError']=value

for index,value in enumerate([True,'false',0,None]):
    for wire in [True,False]:
        reject('invalid-error-flag-'+str(index)+'-'+str(wire),lambda s:invalid_flag(s,value,wire),'Native result mismatch' if wire else 'Converted result differs from wire/default error flag',whole_session=True)
def request(session,method):
    return next(row['message'] for row in session['traffic'] if row['direction']=='sent' and row['message']['method']==method)

def initialize_mutation(session,kind):
    message=request(session,'initialize')
    if kind=='missing-params':message.pop('params')
    elif kind=='missing-protocol':message['params'].pop('protocolVersion')
    elif kind=='wrong-protocol':message['params']['protocolVersion']='owned wrong protocol'
    elif kind=='missing-capabilities':message['params'].pop('capabilities')
    elif kind=='wrong-capabilities':message['params']['capabilities']={'owned':True}
    elif kind=='missing-client':message['params'].pop('clientInfo')
    elif kind=='wrong-client-name':message['params']['clientInfo']['name']='owned wrong client'
    elif kind=='wrong-client-version':message['params']['clientInfo']['version']='owned wrong version'

pinned_cases=0
for kind in ['missing-params','missing-protocol','wrong-protocol','missing-capabilities','wrong-capabilities','missing-client','wrong-client-name','wrong-client-version']:
    pinned_cases+=reject('initialize-'+kind,lambda session:initialize_mutation(session,kind),'Pinned initialize request parameters mismatch',whole_session=True)

def initialize_response_mutation(session,kind):
    init=request(session,'initialize')
    result=next(row['message']['result'] for row in session['traffic'] if row['direction']=='received' and row['message']['id']==init['id'])
    if kind=='missing-capabilities':result.pop('capabilities')
    elif kind=='wrong-capabilities':result['capabilities']={'tools':{'listChanged':True}}
    elif kind=='wrong-server-name':result['serverInfo']['name']='owned wrong server'
    elif kind=='wrong-server-version':result['serverInfo']['version']='owned wrong version'
    session['initialize_result']=copy.deepcopy(result)

for kind in ['missing-capabilities','wrong-capabilities','wrong-server-name','wrong-server-version']:
    pinned_cases+=reject('initialize-response-'+kind,lambda session:initialize_response_mutation(session,kind),'Pinned initialize response mismatch',whole_session=True)

def discovery_mutation(session,kind):
    message=request(session,'server/discover')
    if kind=='missing-params':message.pop('params')
    elif kind=='missing-meta':message['params'].pop('_meta')
    else:
        meta=message['params']['_meta'];prefix='io.modelcontextprotocol/'
        if kind=='missing-protocol':meta.pop(prefix+'protocolVersion')
        elif kind=='wrong-protocol':meta[prefix+'protocolVersion']='owned wrong discovery'
        elif kind=='missing-capabilities':meta.pop(prefix+'clientCapabilities')
        elif kind=='wrong-capabilities':meta[prefix+'clientCapabilities']={'owned':True}
        elif kind=='missing-client':meta.pop(prefix+'clientInfo')
        elif kind=='wrong-client':meta[prefix+'clientInfo']['name']='owned wrong client'

for kind in ['missing-params','missing-meta','missing-protocol','wrong-protocol','missing-capabilities','wrong-capabilities','missing-client','wrong-client']:
    pinned_cases+=reject('discovery-'+kind,lambda session:discovery_mutation(session,kind),'Pinned discovery request metadata mismatch',whole_session=True,discovery_only=True)

def discovery_response_mutation(session,kind):
    message=request(session,'server/discover')
    error=next(row['message']['error'] for row in session['traffic'] if row['direction']=='received' and row['message']['id']==message['id'])
    if kind=='wrong-message':error['message']='owned wrong fallback'
    elif kind=='extra-field':error['owned']=True
    elif kind=='float-code':error['code']=-32601.0

for kind in ['wrong-message','extra-field','float-code']:
    pinned_cases+=reject('discovery-response-'+kind,lambda session:discovery_response_mutation(session,kind),'Pinned discovery fallback response mismatch',whole_session=True,discovery_only=True)
def pagination_mutation(session,kind):
    message=request(session,'tools/list')
    if kind=='request-cursor':message['params']={'cursor':'owned later page'}
    elif kind=='request-empty-params':message['params']={}
    else:
        result=next(row['message']['result'] for row in session['traffic'] if row['direction']=='received' and row['message']['id']==message['id'])
        result['nextCursor']='owned next page' if kind=='response-next-cursor' else ''

pagination_cases=0
for kind in ['request-cursor','request-empty-params','response-next-cursor','response-empty-cursor']:
    pagination_cases+=reject(kind,lambda session:pagination_mutation(session,kind),'Pinned initial tool-list request mismatch' if kind.startswith('request') else 'Pinned tool-list response is not terminal',whole_session=True)
def descriptor_mutation(session,tool_index,kind):
    message=request(session,'tools/list')
    tool=next(row['message']['result']['tools'] for row in session['traffic'] if row['direction']=='received' and row['message']['id']==message['id'])[tool_index]
    if kind=='missing-schema':tool.pop('inputSchema')
    elif kind=='null-schema':tool['inputSchema']=None
    elif kind=='empty-schema':tool['inputSchema']={}
    elif kind=='wrong-type':tool['inputSchema']['type']='string'
    elif kind=='missing-properties':tool['inputSchema'].pop('properties')
    elif kind=='wrong-property-type':
        next(iter(tool['inputSchema']['properties'].values()))['type']='integer'
    elif kind=='missing-required':tool['inputSchema'].pop('required')
    elif kind=='wrong-required':tool['inputSchema']['required']=['owned wrong argument']
    elif kind=='wrong-description':tool['description']='owned wrong description'
    elif kind=='extra-descriptor-field':tool['owned']=True

schema_cases=0
for tool_index in range(4):
    for kind in ['missing-schema','null-schema','empty-schema','wrong-type','missing-properties','wrong-property-type','missing-required','wrong-required','wrong-description','extra-descriptor-field']:
        schema_cases+=reject('descriptor-'+str(tool_index)+'-'+kind,lambda session:descriptor_mutation(session,tool_index,kind),'Pinned tool descriptor/schema mismatch',whole_session=True)
def nested_result_mutation(session,left,right,wire):
    call=next(row['message'] for row in session['traffic'] if row['direction']=='sent' and row['message']['method']=='tools/call')
    result=next(row['message']['result'] for row in session['traffic'] if row['direction']=='received' and row['message']['id']==call['id'])
    if wire:result['structuredContent']={'owned':left}
    session['comparisons'][0]['actual']['structuredContent']={'owned':right}

json_type_cases=0
for index,(left,right) in enumerate([(True,1),(False,0),(True,1.0),(False,0.0),(1,1.0),({'ok':True},{'ok':1}),([True],[1]),({'nested':[{'ok':False}]},{'nested':[{'ok':0}]})]):
    for wire in [True,False]:
        json_type_cases+=reject('nested-json-type-'+str(index)+'-'+str(wire),lambda session:nested_result_mutation(session,left,right,wire),'Native result mismatch' if wire else 'Converted result differs from wire/default error flag',whole_session=True)
def extra_envelope_field(session,direction,field):
    call=next(row['message'] for row in session['traffic'] if row['direction']=='sent' and row['message']['method']=='tools/call')
    message=call if direction=='sent' else next(row['message'] for row in session['traffic'] if row['direction']=='received' and row['message']['id']==call['id'])
    message[field]={}

extra_envelope_cases=0
for direction,fields in [('sent',['unexpected','_meta']),('received',['params','unexpected','_meta'])]:
    for field in fields:
        extra_envelope_cases+=reject('extra-envelope-'+direction+'-'+field,lambda session:extra_envelope_field(session,direction,field),'Invalid request envelope' if direction=='sent' else 'Invalid response envelope',whole_session=True)
def reject_raw(name,raw,message):
    negative=work/(name+'.json');negative.write_text(raw,encoding='utf-8')
    try:verify(negative)
    except ValueError as error:
        if str(error)!=message:raise
    else:raise ValueError('Verifier accepted '+name)

raw_json_cases=0
for index in range(4):
    for kind in ['converted-flag','response-id','request-method']:
        changed=copy.deepcopy(original);session=changed['sessions'][index]
        if kind=='converted-flag':
            session['comparisons'][0]['actual']['isError']='OWNED_RAW_VALUE'
            field='isError';replacement='true, "isError": false'
        elif kind=='response-id':
            message=next(row['message'] for row in session['traffic'] if row['direction']=='received')
            correct=message['id'];message['id']='OWNED_RAW_VALUE'
            field='id';replacement='-1, "id": '+str(correct)
        else:
            message=next(row['message'] for row in session['traffic'] if row['direction']=='sent')
            correct=message['method'];message['method']='OWNED_RAW_VALUE'
            field='method';replacement='"owned wrong method", "method": '+json.dumps(correct)
        raw=json.dumps(changed).replace(json.dumps(field)+': "OWNED_RAW_VALUE"',json.dumps(field)+': '+replacement)
        reject_raw('duplicate-'+kind+'-'+str(index),raw,'Duplicate JSON object key');raw_json_cases+=1
for constant in ['NaN','Infinity','-Infinity']:
    changed=copy.deepcopy(original);changed['owned_extra']='OWNED_RAW_CONSTANT'
    raw=json.dumps(changed).replace('"OWNED_RAW_CONSTANT"',constant)
    reject_raw('invalid-constant-'+constant,raw,'Invalid JSON numeric constant');raw_json_cases+=1
print(json.dumps({'passed':True,'real_baseline_comparisons':48,'altered_handshake_cases_rejected':20,'invalid_result_flag_cases_rejected':32,'pinned_initialization_cases_rejected':pinned_cases,'pinned_pagination_cases_rejected':pagination_cases,'pinned_descriptor_cases_rejected':schema_cases,'unobserved_result_field_cases_rejected':json_type_cases,'extra_envelope_cases_rejected':extra_envelope_cases,'raw_json_cases_rejected':raw_json_cases}))
