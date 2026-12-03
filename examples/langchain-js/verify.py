import base64,hashlib,json,sys
from pathlib import Path
CASES=['','H0 native','line1\nline2\r\tend','한글 😀 "quoted" \\ path','zero\0byte','H0'*2048]
DESCRIPTORS=[{'name': 'h0_sha256', 'description': 'Compute native SHA-256 hex digest of UTF-8 text', 'inputSchema': {'type': 'object', 'properties': {'input': {'type': 'string'}}, 'required': ['input']}}, {'name': 'h0_base64', 'description': 'Encode UTF-8 text to Base64 natively', 'inputSchema': {'type': 'object', 'properties': {'input': {'type': 'string'}}, 'required': ['input']}}, {'name': 'h0_merkle_root', 'description': 'Compute content-addressed SHA-256 Merkle root and section count for H0 Tape source', 'inputSchema': {'type': 'object', 'properties': {'source': {'type': 'string'}}, 'required': ['source']}}, {'name': 'h0_cabi_layout', 'description': 'Compute cross-platform C ABI struct size and field offsets from byte widths (e.g. 1,4,8,8)', 'inputSchema': {'type': 'object', 'properties': {'fields': {'type': 'string'}}, 'required': ['fields']}}]
VERSIONS={'@langchain/mcp-adapters': '2.0.3', '@langchain/core': '1.5.1', '@langchain/langgraph': '1.7.7', '@modelcontextprotocol/client': '2.4.0', '@modelcontextprotocol/core': '2.4.0', 'zod': '4.6.7'}
def require(ok,message):
    if not ok:raise ValueError(message)
def object_unique(pairs):
    result={}
    for key,value in pairs:
        require(key not in result,'Duplicate JSON key');result[key]=value
    return result
def invalid_constant(value):raise ValueError('Invalid JSON constant')
def exact(left,right):return json.dumps(left,sort_keys=True,allow_nan=False)==json.dumps(right,sort_keys=True,allow_nan=False)
def verify(path):
    r=json.loads(Path(path).read_text(encoding='utf-8'),object_pairs_hook=object_unique,parse_constant=invalid_constant)
    require(r['passed'] is True and exact(r['versions'],VERSIONS),'Wrong outcome or versions')
    require(r['platform']=='win32' and r['architecture']=='x64' and type(r['model_calls']) is int and r['model_calls']==0 and r['tracing_enabled'] is False,'Wrong execution scope')
    require(type(r['native_bytes']) is int and r['native_bytes']==49152 and r['native_sha256']=='444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1','Wrong native image')
    require(exact([(c['mode'],c['number']) for c in r['contexts']],[('legacy',1),('legacy',2),('auto',1),('auto',2)]),'Incomplete context inventory')
    converted=[{'name':'h0_'+d['name'],'description':d['description'],'schema':d['inputSchema'],'responseFormat':'content_and_artifact'} for d in DESCRIPTORS]
    count=0
    for c in r['contexts']:
        require(c['adapter_close_completed'] is True,'Adapter close incomplete')
        require(c['protocol_era']=='legacy' and c['negotiated_protocol']=='2024-11-05' and exact(c['server_identity'],{'name':'h0-mcp','version':'1.0.0'}) and exact(c['server_capabilities'],{'tools':{}}),'Wrong server metadata')
        require(exact(c['native_discovery'],{'tools':DESCRIPTORS}) and exact(c['converted_tools'],converted),'Wrong complete descriptor/schema inventory')
        require(len(c['comparisons'])==12,'Incomplete comparison inventory')
        hooks=[]
        for index,(value,name) in enumerate((v,n) for v in CASES for n in ['h0_base64','h0_sha256']):
            data=value.encode('utf-8');expected=base64.b64encode(data).decode() if name=='h0_base64' else hashlib.sha256(data).hexdigest();tool_name='h0_'+name;identifier=f"h0-{c['mode']}-{c['number']}-{index}";row=c['comparisons'][index]
            call={'type':'tool_call','name':tool_name,'args':{'input':value},'id':identifier}
            require(exact(row['call'],call) and type(row['input_utf8_bytes']) is int and row['input_utf8_bytes']==len(data) and row['expected']==expected,'Reference or call mismatch')
            actual={'type':'tool','name':tool_name,'tool_call_id':identifier,'status':'success','content':expected,'artifact':[]}
            require(exact(row['actual'],actual),'Wrong converted ToolMessage')
            serialized={'lc':1,'type':'constructor','id':['langchain_core','messages','ToolMessage'],'kwargs':{'status':'success','content':expected,'artifact':[],'tool_call_id':identifier,'name':tool_name,'metadata':{},'additional_kwargs':{},'response_metadata':{}}}
            require(exact(row['serialized'],serialized),'Wrong serialized ToolMessage')
            request={'name':name,'args':{'input':value},'serverName':'h0'};hooks.extend([{'phase':'before','request':request},{'phase':'after','request':{**request,'result':[expected,[]]}}]);count+=1
        require(exact(c['hooks'],hooks),'Wrong observer-hook invocation inventory')
    require(count==48 and type(r['reference_comparisons']) is int and r['reference_comparisons']==48,'Incomplete count')
    return count
if __name__=='__main__':
    require(len(sys.argv)==2,'Usage: python -B verify.py RESULTS_JSON')
    print(json.dumps({'passed':True,'independent_reference_comparisons':verify(sys.argv[1])}))
