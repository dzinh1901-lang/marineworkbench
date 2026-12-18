"""Operator-only capture on an already assigned engineering runner. No regression launch."""
import os
import secrets
import socket
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from intake import HOLD, encoded, readjson, require, sha, streamhash
from review_records import PYTHON, runner


def read_exact(peer, size):
    data = bytearray()
    while len(data)<size:
        block = peer.recv(size-len(data))
        require(block, 'Short read')
        data.extend(block)
    return bytes(data)


def exchange(path, events):
    def operation(name, fn, *args):
        event = dict(op=name,errno=None)
        events.append(event)
        try:
            result = fn(*args)
        except OSError as exc:
            event['errno'] = exc.errno
            raise
        event['errno'] = 0
        return result

    def send(name, peer, raw):
        operation(name,peer.sendall,raw)
        events[-1].update(bytes=len(raw),sha256=sha(raw))

    def receive(name, peer, raw):
        result = operation(name,read_exact,peer,len(raw))
        events[-1].update(bytes=len(result),sha256=sha(result))
        require(result==raw,'Stream mismatch')

    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as server, \
         socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
        server.settimeout(5)
        client.settimeout(5)
        operation('bind',server.bind,path)
        operation('listen',server.listen,1)
        operation('connect',client.connect,path)
        channel,_ = operation('accept',server.accept)
        with channel:
            channel.settimeout(5)
            payload = secrets.token_bytes(32)
            ack = b'ACK'+payload
            send('send',client,payload)
            receive('receive',channel,payload)
            send('ack',channel,ack)
            receive('receive-ack',client,ack)
    operation('cleanup',os.unlink,path)


def capture(assignment, digest, output):
    raw = assignment.read_bytes()
    require(sha(raw)==digest,'Assignment digest mismatch')
    info = readjson(raw)
    require(set(info)=={'job','runner','operator','reviewer','authorization_ref','regression_identity'}
            and all(isinstance(v,str) and v.strip() for v in info.values()),'Missing assignment')
    identity = f'{os.geteuid()}:{os.getegid()}'
    require(identity==info['regression_identity'],'Wrong effective UID:GID')
    with Path(sys.executable).open('rb') as f:
        require(streamhash(f)==PYTHON,'Use the pinned regression interpreter')
    output.mkdir(mode=0o700)
    trace = dict(schema='mwb-observations/1',lane='CI',identity=identity,python_sha256=PYTHON,
                 family='AF_UNIX',type='SOCK_STREAM',events=[],removed=False,
                 utc=datetime.now(timezone.utc).isoformat(),assignment_sha256=digest,
                 **{k:info[k] for k in ('runner','job','authorization_ref')})
    try:
        with tempfile.TemporaryDirectory() as root:
            trace['path']=str(Path(root)/'s')
            exchange(trace['path'],trace['events'])
            trace['removed']=not os.path.lexists(trace['path'])
    except Exception as exc:
        trace.update(error=type(exc).__name__,errno=getattr(exc,'errno',None))
        raise
    finally:
        log=encoded(trace)
        (output/'CI.trace').write_bytes(log)
    require(trace['removed'],'Cleanup failed')
    doc = {k:trace[k] for k in ('lane','utc','python_sha256','identity','family','type')}
    doc.update(info,schema='mwb-runner-evidence/2',decision='PASS',exit_code=0,
               log={'path':'CI.trace','sha256':sha(log)},cleanup=True,
               operations=[e['op'] for e in trace['events'][:-1]])
    for event,key in zip(trace['events'][4:8],('sent','received','ack_sent','ack_received')):
        doc[key]=event['sha256']
    (output/'CI.json').write_bytes(encoded(doc))
    return dict(HOLD,**runner(output,'CI'))
