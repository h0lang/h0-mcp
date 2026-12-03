import { MCPAdapter } from '@langchain/mcp-adapters';
import { ToolMessage } from '@langchain/core/messages';
import { createHash } from 'node:crypto';
import { readFile, open } from 'node:fs/promises';
import { resolve } from 'node:path';
function requireValue(ok,message){if(!ok)throw new Error(message);}
const [nativeArgument,outputArgument]=process.argv.slice(2);
requireValue(process.argv.length===4,'Usage: node replay.mjs NATIVE_EXE NEW_RESULTS_JSON');
requireValue(process.platform==='win32'&&process.arch==='x64','This measured replay requires Windows x64');
requireValue(process.env.LANGSMITH_TRACING==='false'&&process.env.LANGCHAIN_TRACING_V2==='false','Disable LangSmith tracing for this model-free local replay');
const native=resolve(nativeArgument), image=await readFile(native), digest=createHash('sha256').update(image).digest('hex');
requireValue(image.length===49152&&digest==='444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1','Use the exact released native image');
const versions={};
for(const name of ['@langchain/mcp-adapters','@langchain/core','@langchain/langgraph','@modelcontextprotocol/client','@modelcontextprotocol/core','zod'])versions[name]=JSON.parse(await readFile(new URL('./node_modules/'+name+'/package.json',import.meta.url),'utf8')).version;
requireValue(versions['@langchain/mcp-adapters']==='2.0.3'&&versions['@langchain/core']==='1.5.1'&&versions['@langchain/langgraph']==='1.7.7','Unexpected pinned LangChain versions');
const output=await open(resolve(outputArgument),'wx');
const report={passed:false,node:process.version,platform:process.platform,architecture:process.arch,versions,native_bytes:image.length,native_sha256:digest,model_calls:0,tracing_enabled:false,contexts:[],scope:'Direct converted LangChain ToolMessage invocation over local stdio. No Agent, model, arbitrary terminal/file/network tool, Apogee workaround, full protocol conformance, performance, endorsement or outside adoption. Adapter close completion only; native OS exit/reaping not independently inspected.'};
const cases=['','H0 native','line1\nline2\r\tend','한글 😀 "quoted" \\ path','zero\0byte','H0'.repeat(2048)];
const rawNames=['h0_base64','h0_cabi_layout','h0_merkle_root','h0_sha256'];
try{
 for(const mode of ['legacy','auto'])for(const number of [1,2]){
  const context={mode,number,hooks:[],comparisons:[],adapter_close_completed:false};report.contexts.push(context);
  const adapter=new MCPAdapter({servers:{h0:{transport:'stdio',command:native,args:[],mode,stderr:'pipe',restart:{enabled:false}}},defaultToolTimeout:15000,beforeToolCall(request){context.hooks.push({phase:'before',request:structuredClone(request)});},afterToolCall(request){context.hooks.push({phase:'after',request:structuredClone(request)});}});
  try{
   const tools=await adapter.listTools();const client=await adapter.getClient('h0');
   requireValue(client!==undefined,'Missing connected MCP client');
   context.server_identity=client.getServerVersion();context.server_capabilities=client.getServerCapabilities();context.protocol_era=client.getProtocolEra();context.negotiated_protocol=client.getNegotiatedProtocolVersion();
   requireValue(context.protocol_era==='legacy'&&context.negotiated_protocol==='2024-11-05','Unexpected negotiated protocol');
   context.native_discovery=await client.listTools();
   requireValue(JSON.stringify(context.native_discovery.tools.map(t=>t.name).sort())===JSON.stringify(rawNames),'Unexpected native tool inventory');
   context.converted_tools=tools.map(t=>({name:t.name,description:t.description,schema:structuredClone(t.schema),responseFormat:t.responseFormat}));
   requireValue(JSON.stringify(tools.map(t=>t.name).sort())===JSON.stringify(rawNames.map(n=>'h0_'+n)),'Unexpected converted tool inventory');
   for(const input of cases)for(const rawName of ['h0_base64','h0_sha256']){
    const bytes=Buffer.from(input,'utf8');const expected=rawName==='h0_base64'?bytes.toString('base64'):createHash('sha256').update(bytes).digest('hex');
    const tool=tools.find(t=>t.name==='h0_'+rawName);const call={type:'tool_call',name:tool.name,args:{input},id:`h0-${mode}-${number}-${context.comparisons.length}`};
    const actual=await tool.invoke(call,{signal:AbortSignal.timeout(15000)});
    requireValue(actual instanceof ToolMessage&&actual.status==='success'&&actual.content===expected&&actual.tool_call_id===call.id&&actual.name===call.name&&Array.isArray(actual.artifact)&&actual.artifact.length===0,'Incorrect converted ToolMessage');
    context.comparisons.push({call,input_utf8_bytes:bytes.length,expected,actual:{type:actual.getType(),name:actual.name,tool_call_id:actual.tool_call_id,status:actual.status,content:actual.content,artifact:actual.artifact},serialized:actual.toJSON()});
   }
  }finally{await adapter.close();context.adapter_close_completed=true;}
 }
 report.reference_comparisons=report.contexts.reduce((n,c)=>n+c.comparisons.length,0);requireValue(report.reference_comparisons===48,'Incomplete comparisons');report.passed=true;
}catch(error){report.error={name:error.name,message:error.message};throw error;}
finally{await output.writeFile(JSON.stringify(report,null,2)+'\n','utf8');await output.close();}
console.log(JSON.stringify({passed:true,adapter:versions['@langchain/mcp-adapters'],contexts:report.contexts.length,reference_comparisons:report.reference_comparisons,model_calls:0}));
