"""HTTP integration; all calls are local, authenticated by the original viewer token."""
import argparse, getpass, json, os, pathlib, shutil, signal, tempfile, webbrowser, zipfile
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs,unquote,quote
import viewer as core
from archive_plus import Library,Vault,ai_answer,ollama,basename
from render_plus import render_markdown,export_chat,math_png
from pygments.formatters import HtmlFormatter

LIB=None
class Handler(core.Handler):
    def download(self,data,mime,name=None):
        extra={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(name,safe='')} if name else None
        self.headers_for(mime=mime,length=len(data),extra=extra); self.wfile.write(data)
    def do_GET(self):
        u=urlsplit(self.path); q=parse_qs(u.query); val=lambda k,default='':q.get(k,[default])[0]
        if not self.allowed() or val('token')!=core.TOKEN: return self.send_json({'error':'Invalid session'},403)
        if u.path not in ('/api/chats','/api/chat','/api/analytics','/api/sources','/api/compare','/api/export','/api/bulk','/api/math','/api/pygments','/api/summary','/api/semantic','/api/file','/api/image','/api/download'): return super().do_GET()
        try:
            with core.LOCK:
                a=LIB
                if u.path=='/api/summary': return self.send_json(a.summary() if a.sources else None)
                if u.path=='/api/math': return self.download(math_png(val('expr')),'image/png')
                if u.path=='/api/pygments': return self.download(HtmlFormatter(style='monokai').get_style_defs('.codeblock').encode(),'text/css')
                if u.path=='/api/chats': return self.send_json(a.search(q))
                if u.path=='/api/chat':
                    d=a.chat(int(val('id')),val('branch') or None)
                    for m in d['messages']: m['html']=render_markdown(m['text'],core.TOKEN)
                    return self.send_json(d)
                if u.path=='/api/analytics': return self.send_json(a.analytics(val('mode')))
                if u.path=='/api/sources': return self.send_json([{'id':s['id'],'name':s['name'],'count':len(s['chats'])} for s in a.snapshots])
                if u.path=='/api/compare': return self.send_json(a.compare(val('a'),val('b')))
                if u.path=='/api/export':
                    d=a.chat(int(val('id')),val('branch') or None); fmt=val('format','md'); data,mime=export_chat(d,fmt); return self.download(data,mime,basename(d['title'])[:100]+'.'+fmt)
                if u.path=='/api/bulk':
                    with tempfile.TemporaryFile() as out:
                        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED,allowZip64=True) as z:
                            for f,info in zip(a.files,a.infos):
                                if val('category') and f['category']!=val('category'): continue
                                name=basename(f['download_name']).replace('..','_') or 'file'
                                with a.zip.open(info) as src,z.open(f"{f['id']:06d}_{name}",'w',force_zip64=True) as dst: shutil.copyfileobj(src,dst,1024*1024)
                        size=out.tell();out.seek(0);self.headers_for(mime='application/zip',length=size,extra={'Content-Disposition':'attachment; filename="recovered-files.zip"'});shutil.copyfileobj(out,self.wfile);return
                if u.path=='/api/semantic': return self.send_json([{'id':i,'title':a.by_id[i]['title'],'score':round(s,3)} for s,i in a.retrieve(val('q'),val('model') or None)])
                if u.path in ('/api/file','/api/image','/api/download'):
                    i=int(val('id'))
                    if not 0<=i<len(a.files): raise ValueError('Invalid file ID')
                    return super().do_GET()
        except (BrokenPipeError,ConnectionResetError): pass
        except Exception as e: self.send_json({'error':str(e)},400)
    def do_POST(self):
        if not self.allowed() or self.headers.get('X-Viewer-Token')!=core.TOKEN or self.headers.get('Origin') not in (None,f'http://127.0.0.1:{self.server.server_port}'): return self.send_json({'error':'Invalid session'},403)
        path=None
        try:
            with core.LOCK:
                if self.path=='/api/upload':
                    size=int(self.headers.get('Content-Length','0'))
                    if not 0<size<=core.MAX_UPLOAD: raise ValueError('Choose a ZIP up to 20 GiB')
                    with tempfile.NamedTemporaryFile(prefix='gpt-archive-',suffix='.zip',delete=False) as out:
                        path=out.name
                        while size:
                            b=self.rfile.read(min(size,1024*1024))
                            if not b: raise ValueError('Upload interrupted')
                            out.write(b);size-=len(b)
                    added=LIB.add(path,unquote(self.headers.get('X-File-Name','export.zip')));path=None;return self.send_json({**LIB.summary(),'imported':added})
                if self.path=='/api/clear':
                    # Session close does not delete a saved vault; restart to reopen.
                    LIB.close();LIB.sources=[];LIB.hashes.clear();LIB.rebuild();return self.send_json({'ok':True})
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<=1024*1024: raise ValueError('Invalid request size')
                p=json.loads(self.rfile.read(size)); a=LIB
                if self.path=='/api/annotation':
                    i=int(p['id']); n=a.vault.note(a.keys[i]); allowed={'project','tags','notes','bookmarks','category'}
                    for k in allowed & p.keys():
                        v=p[k]
                        if k in ('tags','bookmarks'):
                            if not isinstance(v,list) or not all(isinstance(x,str) for x in v): raise ValueError('Invalid list')
                        elif not isinstance(v,str): raise ValueError('Invalid text')
                        n[k]=v
                    a.vault.set_note(a.keys[i],n);return self.send_json(n)
                if self.path=='/api/ai':
                    model=p.get('model','').strip(); prompt=p.get('prompt','').strip(); mode=p.get('mode','ask')
                    if not model: raise ValueError('Enter a locally installed Ollama chat model')
                    if mode in ('summary','category'):
                        ids=[int(p['id'])]; prompt='Summarize the conversation with key facts and action items.' if mode=='summary' else 'Return exactly one short category name, without explanation, punctuation or Markdown.'
                    else: ids=[i for _,i in a.retrieve(prompt,p.get('embedding') or None)]
                    contexts=[]; sources=[]
                    for i in ids:
                        d=a.chat(i); text='\n'.join(m['role']+': '+m['text'] for m in d['messages']);excerpt=text if len(text)<=14000 else text[:7000]+'\n[Middle omitted]\n'+text[-7000:];sources.append({'id':i,'title':d['title']});contexts.append(f'[{len(sources)}] {d["title"]}\n'+excerpt)
                    if not sources: return self.send_json({'answer':'No matching archive conversations found. Try different terms or an embedding model.','sources':[]})
                    return self.send_json({'answer':ai_answer(prompt,model,'\n\n'.join(contexts)),'sources':sources})
                return self.send_json({'error':'Not found'},404)
        except Exception as e: self.send_json({'error':str(e)},400)
        finally:
            if path and os.path.exists(path): os.unlink(path)

def main():
    global LIB
    p=argparse.ArgumentParser(description='GPT Archive – local knowledge workspace');p.add_argument('zip',nargs='*');p.add_argument('--vault',help='Encrypted SQLite vault path (password prompt)');p.add_argument('--port',type=int,default=8765);p.add_argument('--no-browser',action='store_true'); args=p.parse_args()
    def stop(signum,frame): raise KeyboardInterrupt
    signal.signal(signal.SIGTERM,stop)
    password=getpass.getpass('Vault password: ') if args.vault else None
    vault=Vault(args.vault or ':memory:',password);LIB=Library(vault);core.STATE=LIB
    try:
        for key,name,path in vault.restore(): LIB.add(path,name,key=key,restore=True)
        for path in args.zip: LIB.add(path,pathlib.Path(path).name,owned=False)
        server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler);url=f'http://127.0.0.1:{server.server_port}/?token={core.TOKEN}'; print('GPT Archive v4.1\nOpen:',url,'\nPress Ctrl+C to stop.',flush=True)
        if not args.no_browser: webbrowser.open(url)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
        finally: server.server_close()
    finally: LIB.close();vault.close()
if __name__=='__main__': main()
