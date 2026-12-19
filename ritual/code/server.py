"""Local-only ritual server. Inference is isolated so model errors return JSON."""
import argparse,json,os,subprocess,sys,threading,time
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from model_io import ROOT,config,model_directory
LOCK=threading.Lock()
class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(ROOT/'web'),**kwargs)
    def json_response(self,status,payload):
        body=json.dumps(payload,ensure_ascii=False).encode()
        self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(body)));self.end_headers()
        try:self.wfile.write(body)
        except (BrokenPipeError,ConnectionResetError):pass
    def end_headers(self):
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff');super().end_headers()
    def do_GET(self):
        if self.path=='/api/config':
            try:self.json_response(200,config())
            except Exception as e:self.json_response(500,dict(error=str(e)))
        elif self.path=='/api/sources':
            self.json_response(200,json.loads((ROOT/'texts/sources.json').read_text()))
        elif self.path=='/api/training':
            try:
                folder=model_directory(config());path=folder/'training-log.json'
                rows=json.loads(path.read_text()) if path.exists() else []
                report_path=model_directory(config())/'corpus-report.json'
                report=json.loads(report_path.read_text()) if report_path.exists() else {}
                self.json_response(200,dict(history=rows,corpus=report))
            except Exception as e:self.json_response(500,dict(error=str(e)))
        elif self.path=='/model.pt':
            path=model_directory(config())/'model.pt'
            if not path.exists():self.json_response(404,dict(error='No trained weights yet.'));return
            with path.open('rb') as source:
                self.send_response(200);self.send_header('Content-Type','application/octet-stream');self.send_header('Content-Length',str(os.fstat(source.fileno()).st_size));self.send_header('Content-Disposition','attachment; filename="before-you-smooth-it-away-model.pt"');self.end_headers()
                try:
                    import shutil
                    shutil.copyfileobj(source,self.wfile)
                except (BrokenPipeError,ConnectionResetError):pass
        elif self.path=='/api/status':
            try:
                cfg=config();folder=model_directory(cfg);status=json.loads((folder/'status.json').read_text()) if (folder/'status.json').exists() else {}
                self.json_response(200,dict(model_ready=(folder/'model.pt').exists(),corpus_ready=(ROOT/cfg['model'].get('corpus_directory','texts/prepared')/'passages.jsonl').exists(),model=folder.name,training=status))
            except Exception as e:self.json_response(500,dict(error=str(e)))
        else:super().do_GET()
    def do_POST(self):
        if self.path!='/api/reading':self.json_response(404,dict(error='Unknown endpoint'));return
        if not LOCK.acquire(blocking=False):self.json_response(429,dict(error='Another reading is in progress. Wait a moment.'));return
        try:
            origin=self.headers.get('Origin')
            if origin and origin not in {f'http://127.0.0.1:{self.server.server_port}',f'http://localhost:{self.server.server_port}'}:
                self.json_response(403,dict(error='This local reading can only be requested from its own page.'));return
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=8192:raise ValueError('Invalid request size.')
            request=json.loads(self.rfile.read(n));cfg=config()
            if not (ROOT/cfg['model'].get('corpus_directory','texts/prepared')/'passages.jsonl').exists() or not (model_directory(cfg)/'model.pt').exists():
                self.json_response(409,dict(error='The new literary model is not ready. Its books and training must be completed before it can speak.'));return
            run=subprocess.run([sys.executable,'-B',str(ROOT/'code/server.py'),'--worker'],input=json.dumps(request),capture_output=True,text=True,timeout=120,cwd=str(ROOT))
            if run.returncode:
                print(run.stderr,flush=True);raise RuntimeError('The model process stopped. '+run.stderr.strip()[-400:])
            payload=json.loads(run.stdout)
            if payload.get('error'):self.json_response(400,payload);return
            self.json_response(200,payload)
        except subprocess.TimeoutExpired:self.json_response(504,dict(error='The reading took too long. Please try again.'))
        except Exception as e:self.json_response(500,dict(error=str(e)))
        finally:LOCK.release()
def main():
    p=argparse.ArgumentParser();p.add_argument('--worker',action='store_true');p.add_argument('--port',type=int,default=8766);args=p.parse_args()
    if args.worker:
        try:
            from model_io import generate_reading
            print(json.dumps(generate_reading(json.load(sys.stdin)),ensure_ascii=False))
        except Exception as e:print(json.dumps(dict(error=str(e))))
        return
    httpd=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    print(f'Before You Smooth It Away — http://127.0.0.1:{args.port}',flush=True)
    try:httpd.serve_forever()
    except KeyboardInterrupt:print('\nServer stopped.')
    finally:httpd.server_close()
if __name__=='__main__':main()
