"""DSH pet loopback adapter. No cloud fallback, no request logging."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.client import HTTPConnection
from pathlib import Path
import json
import os
import re
import socket
import subprocess
import threading
import time

ROOT = Path(__file__).resolve().parent
HOST = '127.0.0.1'
PORT = 18183
WORKER = 18184
ALIAS = 'qwen-pet'
IDLE = 90
MODELS = ROOT / 'models' / 'unsloth'
VISION = MODELS / 'Qwen3-VL-4B-Instruct-GGUF'
TEXT = MODELS / 'Qwen3-4B-Instruct-2507-GGUF' / 'Qwen3-4B-Instruct-2507-Q4_K_M.gguf'
DATA = {
    'text': (TEXT, 'qwen3-4b-instruct'),
    'vision': (VISION / 'Qwen3-VL-4B-Instruct-Q4_K_M.gguf', 'qwen3-vl-4b-instruct'),
}
guard = threading.Lock()


def prepare(data):
    if not isinstance(data, dict) or data.get('model') != ALIAS:
        raise ValueError('Select qwen-pet')
    messages = data.get('messages')
    if not isinstance(messages, list) or not messages:
        raise ValueError('Expected messages')
    safe = []
    for m in messages:
        role = m['role']
        if role not in ('system','user','assistant'):
            raise ValueError('Only chat messages are supported')
        content = m['content']
        if isinstance(content, list):
            parts = []
            for p in content:
                if p['type'] == 'text' and isinstance(p['text'], str):
                    parts.append({'type':'text','text':p['text']})
                elif p['type'] == 'image_url':
                    image = p['image_url']['url']
                    if not re.match(r'^data:image/(?:jpeg|jpg|png|webp|bmp|gif);base64,', image, flags=re.I):
                        raise ValueError('Only inline images are accepted')
                    parts.append({'type':'image_url','image_url':{'url':image}})
                else:
                    raise ValueError('Unsupported content')
            content = parts
        elif not isinstance(content, str):
            raise ValueError('Expected message text')
        safe.append({'role':role,'content':content})
    # Respect the pet's system prompt and the latest user message. Only trim old turns.
    def cost(m):
        c=m['content']
        if isinstance(c,str):
            return 10+len(c)
        return 10+sum(len(p['text']) if p['type']=='text' else 1100 for p in c)
    head = 1 if safe[0]['role']=='system' else 0
    while len(safe)>head+1 and sum(map(cost,safe))>5050:
        del safe[head]
        while len(safe)>head+1 and safe[head]['role']=='assistant':
            del safe[head]
    mode = 'vision' if any(isinstance(m['content'],list) and
        any(p['type']=='image_url' for p in m['content']) for m in safe) else 'text'
    payload={'model':DATA[mode][1], 'messages':safe, 'stream':bool(data.get('stream')),
             'temperature':min(1.5,max(0,float(data.get('temperature',0.7)))),
             'max_tokens':max(1,min(int(data.get('max_tokens',1024)),1536))}
    return mode, payload


class Engine:
    proc = None
    mode = None
    touched = 0

    def stop(self):
        p = self.proc
        if p and p.poll() is None:
            p.terminate()
            p.wait(timeout=10)
        self.proc = self.mode = None

    def ensure(self,mode):
        if self.proc and self.proc.poll() is None and self.mode==mode:
            return
        self.stop()
        model, alias = DATA[mode]
        if not model.is_file():
            raise RuntimeError('Model not installed')
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            s.bind((HOST, WORKER))
        args=[str(ROOT/'runtime'/'llama-server.exe'),'-m',str(model),'--alias',alias,
              '--offline','--host',HOST,'--port',str(WORKER),'--no-ui','--no-agent',
              '--no-ui-mcp-proxy','--no-slots','--cors-origins','localhost',
              '-c','8192','-np','1','-t','6','-ngl','auto','--device','Vulkan0','-fa','auto',
              '--cache-ram','0','--no-cache-idle-slots','--jinja','--sleep-idle-seconds','120']
        if mode=='vision':
            args+=['--mmproj',str(VISION/'mmproj-F16.gguf'),'--image-max-tokens','1024']
        self.proc=subprocess.Popen(args, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        self.mode=mode
        until=time.monotonic()+75
        while time.monotonic()<until and self.proc.poll() is None:
            conn=HTTPConnection(HOST,WORKER,timeout=1)
            try:
                conn.request('GET','/health')
                r=conn.getresponse()
                if r.status==200 and json.loads(r.read()).get('status')=='ok' and self.proc.poll() is None:
                    return
            except (OSError,ValueError):
                pass
            finally:
                conn.close()
            time.sleep(.3)
        self.stop()
        raise RuntimeError('Unable to load model')


engine=Engine()


class PetServer(ThreadingHTTPServer):
    allow_reuse_address=False
    daemon_threads=True
    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def service_actions(self):
        if guard.acquire(False):
            try:
                if engine.proc and time.monotonic()-engine.touched>IDLE:
                    engine.stop()
            finally:
                guard.release()

    def handle_error(self, request, client_address):
        pass


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    def allowed(self):
        return (self.headers.get('Host')==f'{HOST}:{PORT}' and
                not self.headers.get('Origin') and not self.headers.get('Sec-Fetch-Site'))

    def result(self, status, obj):
        body=json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.allowed():
            return self.send_error(403)
        if self.path=='/health':
            return self.result(200,{'service':'pet-local','pid':os.getpid(),'loaded':engine.mode,
                                    'busy':guard.locked(), 'idle_seconds':IDLE})
        if self.path=='/v1/models':
            return self.result(200,{'object':'list','data':[{'id':ALIAS,'object':'model'}]})
        self.send_error(404)

    def do_POST(self):
        if not self.allowed():
            return self.send_error(403)
        if self.path!='/v1/chat/completions':
            return self.send_error(404)
        if self.headers.get_content_type()!='application/json':
            return self.send_error(415)
        try:
            n=int(self.headers['Content-Length'])
            if not 0<n<=32*1024**2:
                return self.send_error(413)
            mode,data=prepare(json.loads(self.rfile.read(n)))
        except (TypeError,ValueError,KeyError,IndexError):
            return self.result(400,{'error':{'message':'只支持本地文字和内嵌图片，请检查消息格式。'}})
        if not guard.acquire(timeout=55):
            return self.result(503,{'error':{'message':'桌宠模型正忙，请稍后再试。'}})
        conn=None
        started=False
        try:
            engine.ensure(mode)
            conn=HTTPConnection(HOST,WORKER,timeout=155)
            conn.request('POST','/v1/chat/completions',json.dumps(data,ensure_ascii=False).encode(),
                         {'Content-Type':'application/json'})
            res=conn.getresponse()
            if res.status!=200:
                res.read(4096)
                msg='上下文过长，请缩短消息或新开对话。' if res.status in (400,413) else '本地模型处理失败，请稍后重试。'
                return self.result(res.status,{'error':{'message':msg}})
            started=True
            self.send_response(200)
            self.send_header('Content-Type','text/event-stream' if data['stream'] else 'application/json')
            self.send_header('Cache-Control','no-store')
            self.send_header('Connection','close')
            self.end_headers()
            while True:
                part=res.read1(32768)
                if not part:
                    break
                self.wfile.write(part)
                self.wfile.flush()
        except Exception:
            if not started:
                self.result(503,{'error':{'message':'本地千问未能加载，请检查可用显存和模型文件。'}})
        finally:
            if conn:
                conn.close()
            engine.touched=time.monotonic()
            guard.release()


def infer_local_tools(payload):
    """Internal only. Share the running model, lifecycle and lock with normal chat."""
    if not guard.acquire(timeout=5):
        raise TimeoutError("model busy")
    conn = None
    try:
        engine.ensure('text')
        conn = HTTPConnection(HOST, WORKER, timeout=35)
        body = dict(payload, model=DATA['text'][1], stream=False)
        conn.request('POST', '/v1/chat/completions', json.dumps(body).encode(),
                     {'Content-Type': 'application/json'})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError('tool inference failed')
        return json.load(response)['choices'][0]
    finally:
        if conn:
            conn.close()
        engine.touched = time.monotonic()
        guard.release()


def serve_knowledge(infer=None):
    """Start the optional retrieval layer without blocking the original API."""
    import sys
    sys.path.insert(0,str(ROOT/'rag'))
    from gateway import serve
    try:
        serve(infer, engine if infer else None, guard if infer else None)
    except OSError:
        # A second launch can find an existing listener.
        return


if __name__=='__main__':
    try:
        server=PetServer((HOST,PORT),Handler)
    except OSError:
        # An already-running text/vision service may predate RAG.
        conn=HTTPConnection(HOST,PORT,timeout=3)
        try:
            conn.request('GET','/health')
            if json.load(conn.getresponse()).get('service')!='pet-local':
                raise RuntimeError('Unexpected service on local port')
        finally:
            conn.close()
        serve_knowledge()
    else:
        with server:
            threading.Thread(target=serve_knowledge,args=(infer_local_tools,),daemon=True,name='pet-rag').start()
            try:
                server.serve_forever(poll_interval=2)
            finally:
                engine.stop()
