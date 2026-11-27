"""Copy the distributable runtime payload into the installed venv."""
from pathlib import Path
import os
import shutil
import sys


def copy_checked(source: Path, destination: Path) -> None:
    if source.resolve() == destination.resolve():
        return
    staged = destination.with_name(destination.name + '.new')
    try:
        shutil.copyfile(source, staged)
        if staged.read_bytes() != source.read_bytes():
            raise OSError(f'Copy verification failed: {source}')
        os.replace(staged, destination)
    finally:
        staged.unlink(missing_ok=True)


def install(payload: Path, destination: Path, installer: Path) -> None:
    required = ['face-color-api.pyw', 'install_runtime_files.py']
    for name in required:
        if not (payload / name).is_file():
            raise FileNotFoundError(payload / name)
    destination.mkdir(parents=True, exist_ok=True)
    for name in required:
        copy_checked(payload / name, destination / name)
    copy_checked(installer, destination / 'install_runtime.bat')
    readme = payload / 'README.md'
    if not readme.is_file():
        readme = payload.parent / 'README.md'
    if readme.is_file():
        copy_checked(readme, destination / 'README.md')
    (destination / 'presets').mkdir(exist_ok=True)
    (destination / 'tmp').mkdir(exist_ok=True)
    if (payload / 'models' / 'README.txt').is_file():
        (destination / 'models').mkdir(exist_ok=True)
        copy_checked(payload / 'models' / 'README.txt', destination / 'models' / 'README.txt')
    print(f'Runtime code installed: {destination}')


def stop_server(host='127.0.0.1', port=42971, reply_port=42972, timeout=15.0):
    """Gracefully stop only a recognized Face Color Match server before update."""
    import json
    import socket
    import time
    import uuid

    def listening():
        try:
            with socket.create_connection((host, port), timeout=0.3):
                return True
        except OSError:
            return False

    if not listening():
        return
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind((host, reply_port))
        listener.listen(4)
        listener.settimeout(3.0)

        def request(command):
            request_id = uuid.uuid4().hex
            message = {'protocol': 1, 'request_id': request_id, 'type': command, 'message': {}}
            with socket.create_connection((host, port), timeout=1.0) as sender:
                sender.sendall((json.dumps(message) + '\n').encode('utf-8'))
            deadline = time.monotonic() + 4.0
            while time.monotonic() < deadline:
                listener.settimeout(max(0.01, deadline - time.monotonic()))
                connection, _ = listener.accept()
                with connection:
                    connection.settimeout(1.0)
                    with connection.makefile('rb') as stream:
                        raw = stream.readline(1024 * 1024)
                    reply = json.loads(raw)
                if reply.get('request_id') != request_id:
                    continue
                if reply.get('type') != 'answer':
                    raise RuntimeError('Server is busy or rejected the update request.')
                return reply.get('message') or {}
            raise TimeoutError('Server did not answer the update request.')

        info = request('ping')
        # Old supported versions do not include app, so recognize their model
        # basename and protocol too. Never send shutdown to an unrelated service.
        model = str(info.get('yunet_model', '')).replace('\\', '/').split('/')[-1]
        if (info.get('protocol') != 1 or model != 'face_detection_yunet_2023mar.onnx'
                or (info.get('app') is not None and info['app'] != 'Face Color Match')):
            raise RuntimeError('Port is occupied by an unrecognized service; update stopped.')
        request('shutdown')
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not listening():
            return
        time.sleep(0.1)
    raise TimeoutError('Face Color Match did not stop; runtime files were not updated.')


if __name__ == '__main__':
    try:
        if sys.argv[1:] == ['--stop-server']:
            stop_server()
        else:
            install(*(Path(v) for v in sys.argv[1:4]))
    except Exception as exc:
        print(f'[ERROR] {exc}', file=sys.stderr)
        raise SystemExit(1)
