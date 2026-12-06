"""Check actual SDK results against freshly computed standard-library references."""
import json
from pathlib import Path
import sys
from fixture_cases import fixtures


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(path):
    report = json.loads(Path(path).read_text(encoding='utf-8'))
    require(report['completed'] is True, 'Incomplete run')
    require(report['model_calls'] == 0, 'Unexpected model count')
    require(report['sdk_version'] == '2.4.1', 'SDK package version differs')
    require(report['sdk_assembly'].startswith('2.4.1+'), 'Loaded SDK assembly version differs')
    require(report['native_bytes'] == 59904 and report['native_sha256'] ==
            '17a4bc6fdf28407d77444518ca1518484684831da08f533c797fe296b587b232', 'Native pin differs')
    names = ['h0_base64', 'h0_base64_decode', 'h0_cabi_layout', 'h0_merkle_root', 'h0_sha256']
    require(len(report['sessions']) == 2, 'Two discoveries required')
    for index, session in enumerate(report['sessions']):
        require(session['session'] == index and session['tools'] == names, 'Discovery differs')
        require(session['server']['version'] == '0.1.11', 'Server version differs')
        require(session['negotiated_protocol'] == '2024-11-05', 'Negotiated protocol differs')
    reference = fixtures()
    expected = [(0, item, False) for item in reference['positive']]
    for bad, recovery in zip(reference['negative'], reference['recovery']):
        expected.extend([(0, bad, True), (0, recovery, False)])
    expected.extend((1, item, False) for item in reference['reconnect'])
    require(len(report['outcomes']) == len(expected) == 35, 'Coverage count differs')
    for actual, (session, item, negative) in zip(report['outcomes'], expected):
        require(actual['session'] == session and actual['label'] == item['label'], 'Order or session differs')
        require(actual['tool'] == item['tool'] and actual['input'] == item['arguments'], 'Actual call input differs')
        if negative:
            require(actual['error_code'] == -32602 and actual['exception_type'] ==
                    'ModelContextProtocol.McpProtocolException', 'Expected typed protocol error missing')
        else:
            require(actual['expected'] == item['expected'], 'Retained reference differs')
            require(actual['result'].get('isError', False) is False, 'Tool error')
            require(actual['result']['content'] == [{'type': 'text', 'text': item['expected']}], 'Result differs')
    require(report['stderr'] == [], 'Native stderr was not empty')
    return {'passed': True, 'tool_outcomes': 35, 'positive_references': 23,
            'typed_protocol_errors': 5, 'same_connection_recoveries': 5,
            'new_client_second_session_results': 2, 'five_tool_discoveries': 2,
            'negotiated_protocol': '2024-11-05', 'model_calls': 0,
            'native_OS_reaping_independently_inspected': False}


if __name__ == '__main__':
    print(json.dumps(verify(sys.argv[1]), indent=2))
