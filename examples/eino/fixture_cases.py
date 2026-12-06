"""Generate the complete replay inputs and independent standard-library references."""
import base64
import ctypes
import hashlib
import json


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def merkle(source):
    lines = [line.strip(b' \t\r') for line in source.encode('utf-8').split(b'\n')]
    sections = [line for line in lines if line and line[:1] not in (b'#', b'>')]
    leaves = b''.join(hashlib.sha256(b'H0SEC\0' + line).digest() for line in sections)
    return 'root ' + hashlib.sha256(b'H0ROOT\0' + leaves).hexdigest() + ' sections=' + str(len(sections))


def cabi(fields):
    widths = {1: ctypes.c_uint8, 2: ctypes.c_uint16, 4: ctypes.c_uint32, 8: ctypes.c_uint64}
    layout = type('ReferenceLayout', (ctypes.Structure,), {
        '_fields_': [('f' + str(i), widths[int(width)]) for i, width in enumerate(fields.split(','))]
    })
    offsets = [str(getattr(layout, name).offset) for name, _ in layout._fields_]
    return 'size=' + str(ctypes.sizeof(layout)) + ' offsets=[' + ','.join(offsets) + ']'


def fixtures():
    positive = []
    texts = ['', 'H0!', '한글 🔧', '\0', '\ufeffa\nb\r\n', 'a' * 16384]
    for i, text in enumerate(texts):
        encoded = base64.b64encode(text.encode('utf-8')).decode('ascii')
        positive.extend([
            {'label': 'sha-' + str(i), 'tool': 'h0_sha256', 'arguments': {'input': text}, 'expected': sha(text)},
            {'label': 'encode-' + str(i), 'tool': 'h0_base64', 'arguments': {'input': text}, 'expected': encoded},
            {'label': 'decode-' + str(i), 'tool': 'h0_base64_decode', 'arguments': {'input': encoded}, 'expected': text},
        ])
    for i, source in enumerate(['', '# comment\n>+1\n0one 7\n0two 9\n']):
        positive.append({'label': 'merkle-' + str(i), 'tool': 'h0_merkle_root',
                         'arguments': {'source': source}, 'expected': merkle(source)})
    for i, fields in enumerate(['1,4,8,8', '8', '2,1,4']):
        positive.append({'label': 'cabi-' + str(i), 'tool': 'h0_cabi_layout',
                         'arguments': {'fields': fields}, 'expected': cabi(fields)})
    bad = [('h0_base64_decode', {'input': 'Zh=='}), ('h0_base64_decode', {'input': '/w=='}),
           ('h0_base64_decode', {'input': 'Zg='}), ('h0_cabi_layout', {'fields': '1,,4'}),
           ('h0_base64', {'input': 'x' * 16385})]
    negative = [{'label': 'invalid-' + str(i), 'tool': tool, 'arguments': args}
                for i, (tool, args) in enumerate(bad)]
    recovery = [{'label': 'recovery-' + str(i), 'tool': 'h0_sha256',
                 'arguments': {'input': 'recovery ' + str(i)}, 'expected': sha('recovery ' + str(i))}
                for i in range(5)]
    reconnect = [
        {'label': 'fresh-decode', 'tool': 'h0_base64_decode', 'arguments': {'input': 'SDAh'}, 'expected': 'H0!'},
        {'label': 'fresh-sha', 'tool': 'h0_sha256', 'arguments': {'input': 'fresh'}, 'expected': sha('fresh')},
    ]
    return {'positive': positive, 'negative': negative, 'recovery': recovery, 'reconnect': reconnect}


def write_fixtures(path):
    path.write_bytes((json.dumps(fixtures(), ensure_ascii=False, indent=2) + '\n').encode('utf-8'))


if __name__ == "__main__":
    from pathlib import Path
    write_fixtures(Path(__file__).with_name("fixtures.json"))
