"""Linux x64 platform guard using the unchanged published MCPToolset session."""
import argparse,asyncio,hashlib,importlib.metadata,json,platform,sys,types
from pathlib import Path

sys.dont_write_bytecode=True
NATIVE_SHA256='69d1e325ceaa4b49588b798302ba50594794fee0301a4a6ab43ca2e341fb9421'
SESSION_SOURCE_SHA256='165457dbec7de907390bed3593a385a2ab49a4318411029c11c79653dcc7cca4'

def require(ok,message):
    if not ok:raise ValueError(message)

def load_session_source(source):
    content=source.read_bytes()
    require(hashlib.sha256(content).hexdigest()==SESSION_SOURCE_SHA256,'Pinned shared session source changed')
    published=types.ModuleType('h0_published_session')
    published.__file__=str(source)
    exec(compile(content,str(source),'exec'),published.__dict__)
    return published

async def run(binary,work):
    require(platform.system()=='Linux' and platform.machine()=='x86_64','Linux x64 required')
    with binary.open('rb') as stream:image=stream.read(47648)
    require(len(image)==47647 and hashlib.sha256(image).hexdigest()==NATIVE_SHA256,'Use the exact released Linux x64 image')
    source=Path(__file__).resolve().with_name('replay.py')
    published=load_session_source(source)
    published.configure_work(work)
    from pydantic_ai import models
    versions={n:importlib.metadata.version(n) for n in ['pydantic-ai-slim','fastmcp-slim','mcp','mcp-types','pydantic']}
    require(versions['pydantic-ai-slim']=='2.78.0' and versions['fastmcp-slim']=='4.2.5' and versions['mcp']=='2.3.0','Install the pinned Linux requirements')
    report={'passed':False,'requested_modes':['legacy','auto'],'python':platform.python_version(),'platform':platform.platform(),'versions':versions,'native_bytes':len(image),'native_sha256':NATIVE_SHA256,'session_source_sha256':SESSION_SOURCE_SHA256,'sessions':[],'scope':'Direct Linux x64 MCPToolset calls only; no Agent/model, performance, token savings or outside adoption. SDK disconnect and transport close checked; OS-level native exit/reaping not independently inspected.'}
    with models.override_allow_model_requests(False):
        report['model_requests_allowed']=models.ALLOW_MODEL_REQUESTS
        for mode in report['requested_modes']:
            for number in [1,2]:report['sessions'].append(await published.session(binary,mode,number))
    report['reference_comparisons']=sum(len(s['comparisons']) for s in report['sessions'])
    report['ping_checks']=sum(s['ping_checks'] for s in report['sessions'])
    require(report['reference_comparisons']==48 and report['ping_checks']==24,'Incomplete SDK replay')
    report['passed']=True
    return report

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--binary',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--work-root',type=Path,default=Path(__file__).resolve().parent/'.h0-linux-replay-work')
    args=parser.parse_args()
    require(not args.output.exists(),'Choose a fresh result path')
    report=asyncio.run(run(args.binary.resolve(strict=True),args.work_root))
    with args.output.open('x',encoding='utf-8') as stream:json.dump(report,stream,ensure_ascii=True,indent=2)
    print(json.dumps({'passed':True,'references':48,'pings':24,'SDK_contexts':4}))

if __name__=='__main__':main()
