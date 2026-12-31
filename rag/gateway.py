"""RAG gateway for the local pet. Forwards only to the original loopback adapter."""
from http.server import ThreadingHTTPServer
from http.client import HTTPConnection
from pathlib import Path
import json
import os
import socket
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0]=[str(ROOT),str(ROOT/'rag')]
import pet_bridge as backend
from local_kb import KB, augment, IGNORE, PREFIX
from zhiji.inventory import try_inventory
from zhiji.function_calling import try_tools
from zhiji import workflows, repairs, vision_diagnosis, react

PORT=18185
HOST=backend.HOST
ALIAS=backend.ALIAS


class LocalServer(ThreadingHTTPServer):
    allow_reuse_address=False
    daemon_threads=True

    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def handle_error(self, request, client_address):
        pass


class Handler(backend.Handler):
    def allowed(self):
        return (self.headers.get('Host')==f'{HOST}:{PORT}' and
                not self.headers.get('Origin') and not self.headers.get('Sec-Fetch-Site'))

    def do_GET(self):
        if not self.allowed():
            return self.send_error(403)
        if self.path=='/health':
            return self.result(200,{'service':'pet-rag','pid':os.getpid(),'rag':KB.stats()})
        if self.path=='/v1/models':
            return self.result(200,{'object':'list','data':[{'id':ALIAS,'object':'model'}]})
        self.send_error(404)

    def begin_reply(self,stream):
        self.send_response(200)
        self.send_header('Content-Type','text/event-stream' if stream else 'application/json')
        self.send_header('Cache-Control','no-store')
        self.send_header('Connection','close')
        self.end_headers()

    def event(self,obj):
        self.wfile.write(b'data: '+json.dumps(obj,ensure_ascii=False).encode()+b'\n\n')
        self.wfile.flush()

    def local_reply(self,stream,content):
        base=dict(id='chatcmpl-local-'+str(time.time_ns()),model=ALIAS,created=int(time.time()))
        msg={'role':'assistant','content':content}
        if not stream:
            return self.result(200,dict(base,object='chat.completion',
                choices=[dict(index=0,message=msg,finish_reason='stop')]))
        self.begin_reply(True)
        for delta,finish in [(msg,None),({},'stop')]:
            self.event(dict(base,object='chat.completion.chunk',
                choices=[dict(index=0,delta=delta,finish_reason=finish)]))
        self.wfile.write(b'data: [DONE]\n\n')

    def with_sources(self,res,stream,refs):
        footer='\n\n检索来源：'+'、'.join(refs)
        if not stream:
            reply=json.load(res)
            reply['choices'][0]['message']['content']+=footer
            reply['rag_sources']=refs
            self.wfile.write(json.dumps(reply,ensure_ascii=False).encode())
            return
        for line in res:
            if line.startswith(b'data:') and line[5:].strip()!=b'[DONE]':
                chunk=json.loads(line[5:])
                for choice in chunk.get('choices',[]):
                    if choice.get('finish_reason') and footer:
                        self.event(dict(chunk,choices=[dict(index=choice['index'],
                            delta={'content':footer},finish_reason=None)]))
                        footer=''
            self.wfile.write(line)
            self.wfile.flush()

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
            request=json.loads(self.rfile.read(n))
            mode,data=backend.prepare(request)
            data['model']=ALIAS
            direct,refs=vision_diagnosis.handle(data['messages'], self.server.repairs.memory),[]
            if mode=='text' and direct is None:
                direct=try_inventory(data['messages'])
                if direct is None:
                    direct=react.handle(data['messages'], self.server.infer)
                if direct is None:
                    direct=workflows.route(data['messages'], self.server.repairs, (IGNORE,PREFIX))
                if direct is None:
                    direct=try_tools(data['messages'],self.server.infer,(IGNORE,PREFIX))
            if direct is None and request.get('rag',True) is not False and mode=='text':
                direct,refs=augment(data['messages'])
                if refs:
                    data['temperature']=min(.2,data['temperature'])
        except (TypeError,ValueError,KeyError,IndexError):
            return self.result(400,{'error':{'message':'只支持本地文字和内嵌图片，请检查消息格式。'}})
        if direct is not None:
            return self.local_reply(data['stream'],direct)
        conn=None
        started=False
        try:
            conn=HTTPConnection(HOST,backend.PORT,timeout=170)
            conn.request('POST','/v1/chat/completions',json.dumps(data,ensure_ascii=False).encode(),
                         {'Content-Type':'application/json'})
            res=conn.getresponse()
            if res.status!=200:
                res.read(4096)
                msg='上下文过长，请缩短消息或新开对话。' if res.status in (400,413) else '本地模型处理失败，请稍后重试。'
                return self.result(res.status,{'error':{'message':msg}})
            started=True
            self.begin_reply(data['stream'])
            if refs:
                return self.with_sources(res,data['stream'],refs)
            while True:
                part=res.read1(32768)
                if not part:
                    break
                self.wfile.write(part)
                self.wfile.flush()
        except Exception:
            if not started:
                self.result(503,{'error':{'message':'请先双击桌面的“启动桌宠千问”，再试一次。'}})
        finally:
            if conn:
                conn.close()


def serve(infer=None, engine=None, guard=None):
    with LocalServer((HOST,PORT),Handler) as server:
        server.infer=infer
        server.repairs=repairs.Repairs(repairs.Host(engine,guard))
        KB.refresh()
        server.serve_forever(poll_interval=2)


if __name__=='__main__':
    serve()
