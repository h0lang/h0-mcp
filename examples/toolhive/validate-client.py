"""Independent client-record gate. Self-tests are synthetic, never runtime evidence."""
import base64
import copy
import ctypes
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent
FIXTURE_SHA='505ea1cba2bf82b958c27970d00d2d5798dac4b5c09f9c67136531213492b4b3'
SOURCE_SHA='a5685d87def816b23a41f4204697c8f863ebfd6adc3d6feebc3f626f907e397e'

def require(value, message):
    if not value: raise ValueError(message)

def oracle(tool,args):
    if tool=='h0_sha256':return hashlib.sha256(args['input'].encode('utf-8')).hexdigest()
    if tool=='h0_base64':return base64.b64encode(args['input'].encode('utf-8')).decode('ascii')
    if tool=='h0_merkle_root':
        parts=[x.strip(b' \t\r') for x in args['source'].encode('utf-8').split(b'\n')]
        parts=[x for x in parts if x and not x.startswith((b'#',b'>'))]
        value=hashlib.sha256(b'H0ROOT\0'+b''.join(hashlib.sha256(b'H0SEC\0'+x).digest() for x in parts)).hexdigest()
        return 'root '+value+' sections='+str(len(parts))
    if tool=='h0_cabi_layout':
        types={1:ctypes.c_uint8,2:ctypes.c_uint16,4:ctypes.c_uint32,8:ctypes.c_uint64}
        widths=[int(x.strip()) for x in args['fields'].split(',')]
        row=type('IndependentRow',(ctypes.Structure,),{'_fields_':[(f'f{i}',types[n]) for i,n in enumerate(widths)]})
        return 'size='+str(ctypes.sizeof(row))+' offsets=['+','.join(str(getattr(row,f'f{i}').offset) for i in range(len(widths)))+']'
    raise ValueError('Unknown tool')

def reference():
    raw=(ROOT/'fixtures/toolhive-cases.json').read_bytes()
    source=(ROOT/'fixtures/h0-mcp.h0').read_bytes()
    require(hashlib.sha256(raw).hexdigest()==FIXTURE_SHA,'fixture SHA256')
    require(hashlib.sha256(source).hexdigest()==SOURCE_SHA,'source SHA256')
    f=json.loads(raw)
    require(len(f['cases'])==14 and len(f['tools'])==4,'reference shape')
    for i,c in enumerate(f['cases']):
        args={'source':source.decode('utf-8')} if c.get('source_fixture') else c['arguments']
        if 'expected' in c:
            require(c['expected']==oracle(c['tool'],args),'independent oracle '+str(i))
        else:
            require(i in (10,12) and type(c['expected_error_code']) is int and c['expected_error_code']==-32602,'error case')
            if i==10:require(args=={'fields':'1,,4'} and c['expected_error_message']=='Expected widths 1,2,4,8','CABI error input')
            else:require(len(args['input'].encode('utf-8'))==16385 and c['expected_error_message']=='Input exceeds 16384 UTF-8 bytes','oversize error input')
    return f

def validate(r,f):
    require(r['format']=='h0-toolhive-original-client-v1','report format')
    for k in ['passed','source_name_description_inputSchema_verified','Close_succeeded']:
        require(r[k] is True,k)
    require(r['native_container_termination_claimed'] is False,'container claim must remain separate')
    for k,v in [('client_connect_attempts',1),('Close_attempts',1),('model_calls',0)]:
        require(type(r[k]) is int and r[k]==v,k)
    require(r['fixture_sha256']==FIXTURE_SHA and r['source_sha256']==SOURCE_SHA,'record identities')
    require(r['explicit_transport']=='streamable-http','transport')
    require(type(r['session_id_initially_present']) is bool,'session observation type')
    require(not r.get('error'),'unexpected client error')
    tools=r['SDK_decoded_tools'];require(type(tools) is list and len(tools)==4,'SDK tool count')
    project=lambda v:[{k:t[k] for k in ('name','description','inputSchema')} for t in v]
    require(project(tools)==project(f['tools']),'source-defined tool fields')
    records=r['cases'];require(type(records) is list and len(records)==14,'actual case count')
    normal=errors=0
    for i,(actual,expected) in enumerate(zip(records,f['cases'])):
        require(type(actual['index']) is int and actual['index']==i,'case index')
        require(actual['label']==expected['label'] and actual['tool']==expected['tool'],'case identity')
        require(actual['verified'] is True and actual['session_id_unchanged'] is True,'case success/session observation')
        if 'expected' in expected:
            require(type(actual.get('text')) is str and actual['text']==expected['expected'],'actual text')
            require(actual.get('rpc_code') is None and not actual.get('rpc_message'),'normal result error conflict')
            normal+=1
        else:
            require(type(actual.get('rpc_code')) is int and actual['rpc_code']==expected['expected_error_code'],'typed integer RPC code')
            require(actual['rpc_message']==expected['expected_error_message'] and actual.get('text') is None,'RPC error message/content')
            errors+=1
    require(normal==12 and errors==2,'outcome totals')
    return {'client_record_valid':True,'calls':14,'expected_texts':12,'typed_RPC_errors':2,'following_recovery_cases_verified':[11,13],
            'one_client_connect_and_Close_observed':True,'raw_wire_or_container_termination_verified_by_this_gate':False,
            'empty_session_ID_does_not_prove_protocol_session':not r['session_id_initially_present']}

def self_test(f):
    synthetic={'format':'h0-toolhive-original-client-v1','passed':True,'fixture_sha256':FIXTURE_SHA,'source_sha256':SOURCE_SHA,
               'client_connect_attempts':1,'explicit_transport':'streamable-http','SDK_decoded_tools':f['tools'],
               'source_name_description_inputSchema_verified':True,'session_id_initially_present':True,'cases':[],
               'Close_attempts':1,'Close_succeeded':True,'native_container_termination_claimed':False,'model_calls':0}
    for i,c in enumerate(f['cases']):
        e={'index':i,'label':c['label'],'tool':c['tool'],'session_id_unchanged':True,'verified':True}
        if 'expected' in c:e['text']=c['expected']
        else:e.update(rpc_code=c['expected_error_code'],rpc_message=c['expected_error_message'])
        synthetic['cases'].append(e)
    validate(synthetic,f)
    mutations=[lambda r:r['cases'][0].update(text='wrong but verified=true'),
               lambda r:r['cases'][10].update(rpc_code='-32602'),
               lambda r:r['cases'][11].update(session_id_unchanged=1),
               lambda r:r.update(Close_succeeded=False),
               lambda r:r['cases'].pop()]
    for mutate in mutations:
        candidate=copy.deepcopy(synthetic);mutate(candidate)
        try:validate(candidate,f)
        except (ValueError,KeyError,TypeError):pass
        else:raise ValueError('negative control incorrectly accepted')
    return {'validator_self_test_passed':True,'synthetic_controls':True,'negative_controls_rejected':len(mutations),'MCP_or_ToolHive_executed':False}

if __name__=='__main__':
    if not __debug__:raise RuntimeError('Normal Python required')
    if len(sys.argv)!=2:raise SystemExit('usage: validate-client.py --self-test | CLIENT_REPORT_JSON')
    f=reference()
    result=self_test(f) if sys.argv[1]=='--self-test' else validate(json.loads(Path(sys.argv[1]).read_bytes()),f)
    print(json.dumps(result,sort_keys=True))
