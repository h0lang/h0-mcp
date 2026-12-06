"""Independently recompute references for the actual Eino adapter report."""
import hashlib
import json
from pathlib import Path
import sys

from fixture_cases import fixtures


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(path):
    report = json.loads(Path(path).read_text(encoding='utf-8'))
    reference = fixtures()
    retained = json.loads(Path(__file__).with_name('fixtures.json').read_text(encoding='utf-8'))
    require(reference == retained, 'Retained fixtures differ from independent references')
    require(report['passed'] is True and not report.get('error'), 'Incomplete or failed replay')
    require(report['native_bytes'] == 59904 and report['native_sha256'] ==
            '17a4bc6fdf28407d77444518ca1518484684831da08f533c797fe296b587b232', 'Native pin differs')
    names = ['h0_base64', 'h0_base64_decode', 'h0_cabi_layout', 'h0_merkle_root', 'h0_sha256']
    require(len(report['sessions']) == 2, 'Two actual client sessions required')
    for number, session in enumerate(report['sessions'], 1):
        require(session['number'] == number and session['tools'] == names, 'Tool discovery differs')
        require(session['protocol'] == '2024-11-05', 'Legacy negotiation differs')
        require(session['close_called'] is True and not session.get('close_error'), 'Ordinary close failed')
        require(session['stderr'] == '', 'Native stderr not empty')
    expected = [(1, c, False) for c in reference['positive']]
    for bad, recovery in zip(reference['negative'], reference['recovery']):
        expected.extend([(1, bad, True), (1, recovery, False)])
    expected.extend((2, c, False) for c in reference['reconnect'])
    require(len(report['outcomes']) == len(expected) == 35, 'Outcome count differs')
    for observed, (session, case, negative) in zip(report['outcomes'], expected):
        require(observed['session'] == session and observed['label'] == case['label'] and
                observed['tool'] == case['tool'], 'Outcome ordering differs')
        if negative:
            require(observed.get('invalid_params_sentinel') is True and bool(observed.get('error')),
                    'SDK invalid-params sentinel missing')
        else:
            require(not observed.get('error') and observed['text'] == case['expected'], 'Reference mismatch')
            result = json.loads(observed['raw_result'])
            require(not result.get('isError') and result['content'] == [{'type': 'text', 'text': case['expected']}],
                    'Original Eino serialized result differs')
    return {'passed': True, 'actual_Eino_InvokableRun_outcomes': 35, 'positive_references': 23,
            'SDK_invalid_params_sentinels': 5, 'same_original_client_recoveries': 5,
            'fresh_second_client_results': 2, 'five_tool_discoveries': 2,
            'legacy_protocol': '2024-11-05', 'ordinary_close_completed': 2,
            'native_OS_reaping_independently_inspected': False,
            'model_calls': 0, 'full_agent_execution': False,
            'fixture_sha256': hashlib.sha256(Path(__file__).with_name('fixtures.json').read_bytes()).hexdigest()}


if __name__ == '__main__':
    print(json.dumps(verify(sys.argv[1]), indent=2))
