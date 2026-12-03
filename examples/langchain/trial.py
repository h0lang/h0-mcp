import argparse,asyncio,base64,hashlib,importlib.metadata,json,sys
from pathlib import Path
from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from langchain.mcp import MCPAdapter

EXPECTED='444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1'
NAMES={'h0_base64','h0_sha256','h0_merkle_root','h0_cabi_layout'}
CASES=['','H0!','native backend','123456789','line1\nline2','\uD55C\uAE00 "quoted" \\ path','tab\tcarriage\rreturn','H0'*2048]
def text_result(value):
 if isinstance(value,str):return value
 if isinstance(value,list) and len(value)==1 and isinstance(value[0],dict) and value[0].get('type')=='text':return value[0]['text']
 raise RuntimeError('Unexpected LangChain tool return shape: '+repr(value))
async def main():
 parser=argparse.ArgumentParser();parser.add_argument('--binary',required=True,type=Path);parser.add_argument('--trace',action='store_true');args=parser.parse_args();root=Path(__file__).resolve().parent;binary=args.binary.resolve(strict=True)
 if hashlib.sha256(binary.read_bytes()).hexdigest()!=EXPECTED or binary.stat().st_size!=49152:raise RuntimeError('Binary checksum/size mismatch')
 mode='optimized-trace' if args.trace else 'normal-direct';command=str(binary);arguments=[]
 if args.trace:command=sys.executable;arguments=['-O','-B',str(root/'trace-mcp.py'),str(binary),str(root/'native-trace.jsonl')]
 report={'mode':mode,'passed':False,'model_driven':False,'cloud_model_or_API_used':False,'binary_sha256':EXPECTED,'binary_bytes':49152,'protocol_mode':'legacy','python':sys.version,'optimization':sys.flags.optimize,'versions':{x:importlib.metadata.version(x) for x in ['langchain','langchain-core','fastmcp','mcp']},'comparisons':[]}
 client=Client(StdioTransport(command=command,args=arguments),mode='legacy');adapter=MCPAdapter(client)
 async def compare(tools,value,phase):
  for name,expected in [('h0_base64',base64.b64encode(value.encode()).decode()),('h0_sha256',hashlib.sha256(value.encode()).hexdigest())]:
   actual=await tools[name].ainvoke({'input':value});row={'phase':phase,'tool':name,'input':value,'input_UTF8_bytes':len(value.encode()),'expected':expected,'framework_result':actual};report['comparisons'].append(row)
   with (root/(mode+'-events.jsonl')).open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=True,default=str)+'\n')
   if text_result(actual)!=expected:raise RuntimeError(name+' reference mismatch in '+phase)
 try:
  async with adapter:
   discovered=await adapter.list_tools();tools={t.name:t for t in discovered};report['discovered_tools']=sorted(tools)
   if set(tools)!=NAMES:raise RuntimeError('Tool discovery mismatch')
   for value in CASES:await compare(tools,value,'held-open-context')
  await compare(tools,'after context exit','retained-tools-after-exit')
  async with adapter:
   again={t.name:t for t in await adapter.list_tools()}
   if set(again)!=NAMES:raise RuntimeError('Rediscovery mismatch')
   await compare(again,'re-entered','explicit-context-reentry')
  report['passed']=True;report['reference_comparisons_passed']=len(report['comparisons'])
 finally:(root/(mode+'-result.json')).write_text(json.dumps(report,ensure_ascii=True,indent=2,default=str)+'\n',encoding='utf-8')
 print(json.dumps({k:v for k,v in report.items() if k!='comparisons'}))
if __name__=='__main__':asyncio.run(main())
