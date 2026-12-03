"""Reproduce a timestamp-cache collision and load only the verified source."""
import hashlib,importlib.util,json,os,py_compile,tempfile
from pathlib import Path
from replay_linux import load_session_source,SESSION_SOURCE_SHA256

def require(ok,message):
    if not ok:raise ValueError(message)

root=Path(__file__).resolve().parent
content=(root/'replay.py').read_bytes()
require(hashlib.sha256(content).hexdigest()==SESSION_SOURCE_SHA256,'Use the pinned published source')
work=root/'.test-work'/'linux-source'
work.mkdir(parents=True,exist_ok=True)
trial=Path(tempfile.mkdtemp(prefix='cache-',dir=work))
source=trial/'replay.py'
old=b'STALE_CACHE_SENTINEL=True\n'
old+=b'\n'*(len(content)-len(old))
source.write_bytes(old)
os.utime(source,(1700000000,1700000000))
py_compile.compile(str(source),doraise=True,invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
source.write_bytes(content)
os.utime(source,(1700000000,1700000000))
require(hashlib.sha256(source.read_bytes()).hexdigest()==SESSION_SOURCE_SHA256,'Real source not restored')
spec=importlib.util.spec_from_file_location('old_source_loader',source)
previous=importlib.util.module_from_spec(spec);spec.loader.exec_module(previous)
require(getattr(previous,'STALE_CACHE_SENTINEL',False) is True,'Old cache-collision behavior not reproduced')
current=load_session_source(source)
require(not hasattr(current,'STALE_CACHE_SENTINEL') and callable(current.session),'Did not execute the verified session source')
print(json.dumps({'passed':True,'old_timestamp_cache_collision_reproduced':True,'new_loader_executes_verified_source':True,'SDK_or_model_executed':False}))
