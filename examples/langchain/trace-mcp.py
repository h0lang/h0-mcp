import json,subprocess,sys,threading,os
from pathlib import Path
binary,destination=sys.argv[1:];lock=threading.Lock()
def log(direction,message):
 with lock:
  with Path(destination).open('a',encoding='utf-8') as f:f.write(json.dumps({'process_id':os.getpid(),'direction':direction,'message':message},ensure_ascii=True)+'\n')
p=subprocess.Popen([binary],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
def forward():
 for line in sys.stdin.buffer:
  log('request',json.loads(line));p.stdin.write(line);p.stdin.flush()
 p.stdin.close()
threading.Thread(target=forward,daemon=True).start()
for line in p.stdout:
 log('response',json.loads(line));sys.stdout.buffer.write(line);sys.stdout.buffer.flush()
p.wait()
