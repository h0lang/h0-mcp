"""Independently verify complete SDK output and observed JSON-RPC traffic."""
import base64,hashlib,json,sys
from pathlib import Path
CASES=['','H0 native','line1\nline2\r\tend','한글 😀 "quoted" \\ path','zero\0byte','H0'*2048]
TOOLS=['h0_base64','h0_cabi_layout','h0_merkle_root','h0_sha256']
TOOL_DESCRIPTORS=[{'name': 'h0_sha256', 'description': 'Compute native SHA-256 hex digest of UTF-8 text', 'inputSchema': {'type': 'object', 'properties': {'input': {'type': 'string'}}, 'required': ['input']}}, {'name': 'h0_base64', 'description': 'Encode UTF-8 text to Base64 natively', 'inputSchema': {'type': 'object', 'properties': {'input': {'type': 'string'}}, 'required': ['input']}}, {'name': 'h0_merkle_root', 'description': 'Compute content-addressed SHA-256 Merkle root and section count for H0 Tape source', 'inputSchema': {'type': 'object', 'properties': {'source': {'type': 'string'}}, 'required': ['source']}}, {'name': 'h0_cabi_layout', 'description': 'Compute cross-platform C ABI struct size and field offsets from byte widths (e.g. 1,4,8,8)', 'inputSchema': {'type': 'object', 'properties': {'fields': {'type': 'string'}}, 'required': ['fields']}}]
CLIENT_INFO={'name':'ai-sdk-mcp-client','version':'1.0.0'}
INITIALIZE_PARAMS={'protocolVersion':'2025-11-25','capabilities':{},'clientInfo':CLIENT_INFO}
DISCOVERY_PARAMS={'_meta':{'io.modelcontextprotocol/protocolVersion':'2026-07-28','io.modelcontextprotocol/clientCapabilities':{},'io.modelcontextprotocol/clientInfo':CLIENT_INFO}}
INITIALIZE_RESULT={'protocolVersion':'2024-11-05','capabilities':{'tools':{}},'serverInfo':{'name':'h0-mcp','version':'1.0.0'}}
def require(ok,message):
    if not ok:raise ValueError(message)
def unique_object(pairs):
    result={}
    for key,value in pairs:
        require(key not in result,'Duplicate JSON object key')
        result[key]=value
    return result

def invalid_constant(value):
    raise ValueError('Invalid JSON numeric constant')

def verify(path):
    report=json.loads(Path(path).read_text(encoding='utf-8'),object_pairs_hook=unique_object,parse_constant=invalid_constant)
    require(report['passed'] is True and report['sdk']=='2.0.109','Wrong result or SDK')
    require(report['platform']=='win32' and report['architecture']=='x64' and type(report['model_calls']) is int and report['model_calls']==0,'Wrong execution scope')
    require(type(report['native_bytes']) is int and report['native_bytes']==49152 and report['native_sha256']=='444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1','Wrong native release')
    require(all(type(s['protocol_version_discovery']) is bool and type(s['number']) is int for s in report['sessions']),'Invalid SDK session metadata types')
    require([(s['protocol_version_discovery'],s['number']) for s in report['sessions']]==[(True,1),(True,2),(False,1),(False,2)],'Incomplete SDK session inventory')
    count=0
    for session in report['sessions']:
        require(session['sdk_close_completed'] is True and session['tool_names']==TOOLS,'Incomplete close or tools')
        sent=[r['message'] for r in session['traffic'] if r['direction']=='sent']
        received=[r['message'] for r in session['traffic'] if r['direction']=='received']
        methods=[m['method'] for m in sent]
        prefix=['server/discover'] if session['protocol_version_discovery'] else []
        require(methods==prefix+['initialize','notifications/initialized','tools/list']+['tools/call']*12,'Unexpected wire request inventory')
        # Pinned replay envelopes, not a general protocol conformance validator.
        for message in sent:
            if message['method']=='notifications/initialized':
                require(message=={'jsonrpc':'2.0','method':'notifications/initialized'},'Invalid initialized notification envelope')
            else:
                require(type(message.get('id')) is int and message['id']>=0 and set(message) in [{'jsonrpc','id','method'},{'jsonrpc','id','method','params'}],'Invalid request envelope')
        for message in received:
            require(type(message.get('id')) is int and set(message) in [{'jsonrpc','id','result'},{'jsonrpc','id','error'}],'Invalid response envelope')
        ids=[m['id'] for m in sent if 'id' in m]
        require(len(ids)==len(set(ids)) and len(received)==len(ids),'Missing or duplicate responses')
        require([m['id'] for m in received]==ids and all(m['jsonrpc']=='2.0' for m in sent+received),'Wire identity/order mismatch')
        replies={m['id']:m for m in received}
        ordered=[]
        for message in sent:
            ordered.append({'direction':'sent','message':message})
            if 'id' in message:
                ordered.append({'direction':'received','message':replies[message['id']]})
        require(session['traffic']==ordered,'Handshake/call response ordering mismatch')
        if prefix:
            require(sent[0].get('params')==DISCOVERY_PARAMS,'Pinned discovery request metadata mismatch')
            error=replies[sent[0]['id']].get('error')
            require(type(error) is dict and type(error.get('code')) is int and error=={'code':-32601,'message':'Method not found'},'Pinned discovery fallback response mismatch')
        initialize=next(m for m in sent if m['method']=='initialize')
        require(initialize.get('params')==INITIALIZE_PARAMS,'Pinned initialize request parameters mismatch')
        initialization=replies[initialize['id']].get('result')
        require(initialization==INITIALIZE_RESULT and session['initialize_result']==INITIALIZE_RESULT,'Pinned initialize response mismatch')
        listing=next(m for m in sent if m['method']=='tools/list')
        require(listing=={'method':'tools/list','jsonrpc':'2.0','id':listing['id']},'Pinned initial tool-list request mismatch')
        tool_list=replies[listing['id']]['result']
        require('nextCursor' not in tool_list,'Pinned tool-list response is not terminal')
        require(tool_list=={'tools':TOOL_DESCRIPTORS},'Pinned tool descriptor/schema mismatch')
        calls=[m for m in sent if m['method']=='tools/call']
        require(len(session['comparisons'])==12,'Incomplete reference inventory')
        for index,(value,name) in enumerate((v,n) for v in CASES for n in ['h0_base64','h0_sha256']):
            data=value.encode('utf-8')
            expected=base64.b64encode(data).decode() if name=='h0_base64' else hashlib.sha256(data).hexdigest()
            row=session['comparisons'][index];wire=calls[index]
            require(wire['params']=={'name':name,'arguments':{'input':value}},'Tool input mismatch')
            require(row['tool']==name and row['input']==value and type(row['input_utf8_bytes']) is int and row['input_utf8_bytes']==len(data) and row['expected']==expected,'Reference inventory mismatch')
            result=replies[wire['id']]['result']
            require(type(result) is dict and set(result) in [{'content'},{'content','isError'}] and ('isError' not in result or result['isError'] is False) and result['content']==[{'type':'text','text':expected}],'Native result mismatch')
            # The SDK schema supplies the documented optional error flag as false.
            require(type(row['actual']) is dict and set(row['actual'])=={'content','isError'} and row['actual']['isError'] is False and row['actual']['content']==[{'type':'text','text':expected}],'Converted result differs from wire/default error flag')
            count+=1
    require(count==48 and type(report['reference_comparisons']) is int and report['reference_comparisons']==48,'Incomplete count')
    return count
if __name__=='__main__':
    require(len(sys.argv)==2,'Usage: python -B verify.py RESULTS_JSON')
    print(json.dumps({'passed':True,'independent_reference_comparisons':verify(sys.argv[1])}))
