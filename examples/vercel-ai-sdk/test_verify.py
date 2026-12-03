"""Reject reordered negotiation using a real complete replay result as baseline."""
import copy,json,sys,uuid
from pathlib import Path
from verify import verify

if len(sys.argv)!=2:
    raise ValueError('Usage: python -B test_verify.py REAL_RESULTS_JSON')
baseline=Path(sys.argv[1]).resolve(strict=True)
if verify(baseline)!=48:
    raise ValueError('Incomplete real baseline')
original=json.loads(baseline.read_text(encoding='utf-8'))
changed=copy.deepcopy(original)
traffic=changed['sessions'][0]['traffic']
if [row['direction'] for row in traffic[:3]]!=['sent','received','sent']:
    raise ValueError('Unexpected baseline negotiation')
traffic[1],traffic[2]=traffic[2],traffic[1]
work=Path(__file__).resolve().parent/'.verify-regression-work'/uuid.uuid4().hex
work.mkdir(parents=True,exist_ok=False)
negative=work/'initialize-before-discovery-response.json'
negative.write_text(json.dumps(changed),encoding='utf-8')
try:
    verify(negative)
except ValueError as error:
    if str(error)!='Handshake/call response ordering mismatch':
        raise
else:
    raise ValueError('Verifier accepted initialization before discovery response')
print(json.dumps({'passed':True,'real_baseline_comparisons':48,'reordered_negotiation_rejected':True}))
