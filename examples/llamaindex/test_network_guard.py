"""Exercise the real CPython APIs; the audit hook rejects before lookup/connect."""
import json
import socket

def require(value, message):
    if not value:
        raise RuntimeError(message)

if __name__ == '__main__':
    import replay
    initial = len(replay.network_attempts)
    require(initial == 0, 'Unexpected network attempt during SDK import')
    checks = []
    resolvers = [
        ('getaddrinfo', 'socket.getaddrinfo', lambda: socket.getaddrinfo('localhost', 80)),
        ('gethostbyname', 'socket.gethostbyname', lambda: socket.gethostbyname('localhost')),
        ('gethostbyname_ex', 'socket.gethostbyname', lambda: socket.gethostbyname_ex('localhost')),
        ('gethostbyaddr', 'socket.gethostbyaddr', lambda: socket.gethostbyaddr('127.0.0.1')),
        ('getnameinfo', 'socket.getnameinfo', lambda: socket.getnameinfo(('127.0.0.1', 80), 0)),
    ]
    try:
        for name, event, operation in resolvers:
            before = len(replay.network_attempts)
            try:
                operation()
            except RuntimeError as error:
                require(str(error) == 'Network access is outside this local replay: ' + event, 'Wrong rejection')
            else:
                raise RuntimeError('Resolver was not rejected: ' + name)
            require(replay.network_attempts[before:] == [event], 'Attempt not recorded exactly')
            checks.append(name)
        for name in ('connect', 'connect_ex'):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client:
                before = len(replay.network_attempts)
                try:
                    getattr(client, name)(('127.0.0.1', 9))
                except RuntimeError as error:
                    require(str(error) == 'Network access is outside this local replay: socket.connect', 'Wrong connect rejection')
                else:
                    raise RuntimeError('Connection was not rejected: ' + name)
                require(replay.network_attempts[before:] == ['socket.connect'], 'Connection attempt missing')
                checks.append(name)
    finally:
        replay.LOOP.close()
    print(json.dumps({'passed': True, 'actual_API_calls_rejected_before_lookup_or_connect': checks,
        'native_or_model_executed': False, 'SDK_imported': True}))
