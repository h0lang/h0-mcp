import asyncio,base64,hashlib,json,sys,platform
from pathlib import Path
from importlib.metadata import version
from mcp_agent.app import MCPApp
from mcp_agent.config import Settings
from mcp_agent.mcp.gen_client import gen_client
from mcp_agent.agents.agent import Agent

EXPECTED_SHA='444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1'
TOOLS=['h0_base64','h0_cabi_layout','h0_merkle_root','h0_sha256']

def require(ok,message):
    if not ok:raise RuntimeError(message)

def text_result(result,expected):
    require(not result.isError,'Server returned an error')
    require(len(result.content)==1 and result.content[0].type=='text','Unexpected result shape')
    actual=result.content[0].text
    require(actual==expected,'Reference mismatch')
    return actual

async def main():
    executable=Path(sys.argv[1]).resolve()
    require(hashlib.sha256(executable.read_bytes()).hexdigest()==EXPECTED_SHA,'Server hash differs from tested release')
    settings=Settings(_env_file=None,mcp={'servers':{'h0':{'transport':'stdio','command':str(executable),'args':[]}}},usage_telemetry={'enabled':False},otel={'enabled':False},logger={'type':'none','transports':['none'],'progress_display':False})
    app=MCPApp(name='h0-native-fixture',settings=settings)
    record={'framework':'mcp-agent','version':version('mcp-agent'),'mcp_version':version('mcp'),'python':platform.python_version(),'platform':platform.system(),'architecture':platform.machine(),'server_sha256':EXPECTED_SHA,'checks':[],'model_used':False,'external_adoption':False,'passed':False}
    async def checks(label,call):
        for value in ['', 'H0!', '한글😀\n']:
            for name in ['h0_base64','h0_sha256']:
                expected=base64.b64encode(value.encode()).decode() if name=='h0_base64' else hashlib.sha256(value.encode()).hexdigest()
                result=await call(name,{'input':value})
                actual=text_result(result,expected)
                record['checks'].append({'route':label,'tool':name,'input':value,'expected':expected,'actual':actual})
    try:
        async with app.run():
            async with gen_client('h0',app.server_registry,context=app.context) as session:
                tools=await session.list_tools()
                require(sorted(t.name for t in tools.tools)==TOOLS,'Unexpected direct inventory')
                record['direct_tools']=[t.name for t in tools.tools]
                await checks('gen_client',lambda n,a:session.call_tool(n,arguments=a))
            async with Agent(name='h0_fixture',instruction='Deterministic fixture only',server_names=['h0'],context=app.context) as agent:
                tools=await agent.list_tools()
                record['agent_tools']=[t.name for t in tools.tools]
                require(sorted(t.name for t in tools.tools)==['h0_'+name for name in TOOLS],'Unexpected agent inventory')
                await checks('Agent.call_tool',lambda n,a:agent.call_tool('h0_'+n,arguments=a))
        record['passed']=True
    finally:
        Path('trial-result.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'passed':record['passed'],'checks':len(record['checks']),'framework':record['version'],'mcp':record['mcp_version']}))

async def bounded():
    await asyncio.wait_for(main(),timeout=60)

if __name__=='__main__':asyncio.run(bounded())
