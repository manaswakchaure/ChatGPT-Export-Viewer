#!/usr/bin/env python3
"""Local, dependency-free ChatGPT export viewer (Python 3.10+)."""
import argparse, collections, datetime as dt, json, mimetypes, os, pathlib, re, secrets, shutil, tempfile, threading, webbrowser, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs, quote

MAX_UPLOAD = 20 * 1024**3
MAX_JSON = 1024**3
PREVIEW = 256 * 1024
IMAGE_MAX = 25 * 1024**2
TOKEN = secrets.token_urlsafe(24)
LOCK = threading.RLock()
STATE = None

def date(value):
    try: return dt.datetime.fromtimestamp(float(value), dt.timezone.utc).isoformat() if value is not None else ''
    except (ValueError, TypeError, OverflowError, OSError): return str(value or '')

def timestamp(value):
    try: return float(value or 0)
    except (TypeError, ValueError): return 0

def category(name):
    ext = pathlib.PurePosixPath(name).suffix.lower()
    if ext in ('.png','.jpg','.jpeg','.webp','.gif','.bmp','.avif','.heic','.svg'): return 'Images'
    if ext in ('.pdf','.doc','.docx','.ppt','.pptx','.txt','.md','.rtf','.html','.htm'): return 'Documents'
    if ext in ('.csv','.xls','.xlsx','.tsv'): return 'Spreadsheets'
    if ext in ('.json','.jsonl','.xml'): return 'Data'
    if ext in ('.mp3','.wav','.m4a','.ogg','.aac','.flac'): return 'Audio'
    if ext in ('.mp4','.mov','.webm','.mkv'): return 'Video'
    return 'Other'

def file_keys(value):
    return {m.replace('_','-',1) for m in re.findall(r'file[-_][A-Za-z0-9]+', str(value))}

def basename(value):
    return str(value).replace('\\','/').rsplit('/',1)[-1].replace('\x00','').strip()

def detect_format(z, info):
    """Conservative signature detection; never execute or extract files."""
    with z.open(info) as stream: b = stream.read(8192)
    for magic, ext, mime in [(b'\x89PNG\r\n\x1a\n','.png','image/png'),(b'\xff\xd8\xff','.jpg','image/jpeg'),(b'GIF87a','.gif','image/gif'),(b'GIF89a','.gif','image/gif'),(b'%PDF-','.pdf','application/pdf'),(b'BM','.bmp','image/bmp'),(b'ID3','.mp3','audio/mpeg'),(b'OggS','.ogg','audio/ogg'),(b'fLaC','.flac','audio/flac'),(b'\x1f\x8b','.gz','application/gzip'),(b'SQLite format 3\x00','.sqlite','application/vnd.sqlite3')]:
        if b.startswith(magic): return ext,mime,'signature'
    if b.startswith(b'RIFF') and b[8:12] in (b'WEBP',b'WAVE'):
        return ('.webp','image/webp','signature') if b[8:12]==b'WEBP' else ('.wav','audio/wav','signature')
    if b[4:8]==b'ftyp' and len(b)>=12:
        brand=b[8:12]
        if brand in (b'avif',b'avis'): return '.avif','image/avif','signature'
        if brand in (b'heic',b'heix',b'hevc',b'mif1'): return '.heic','image/heic','signature'
        if brand==b'M4A ': return '.m4a','audio/mp4','signature'
        if brand in (b'isom',b'mp41',b'mp42',b'avc1'): return '.mp4','video/mp4','signature'
    if b.startswith((b'PK\x03\x04',b'PK\x05\x06',b'PK\x07\x08')):
        # Inspect nested ZIP directory only for reasonably sized files.
        if info.file_size<=32*1024**2:
            try:
                with z.open(info) as f, zipfile.ZipFile(f) as nested:
                    names=set(nested.namelist())
                    for part,ext,mime in [('word/document.xml','.docx','application/vnd.openxmlformats-officedocument.wordprocessingml.document'),('xl/workbook.xml','.xlsx','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),('ppt/presentation.xml','.pptx','application/vnd.openxmlformats-officedocument.presentationml.presentation')]:
                        if part in names and '[Content_Types].xml' in names: return ext,mime,'signature'
            except (OSError,ValueError,zipfile.BadZipFile,RuntimeError): pass
        return '.zip','application/zip','signature'
    try:
        text=b.decode('utf-8-sig'); printable=bool(text) and all(c.isprintable() or c in '\r\n\t' for c in text)
        if printable and info.file_size<=len(b):
            try:
                if isinstance(json.loads(text),(dict,list)): return '.json','application/json','content'
            except ValueError: pass
        if printable: return '.txt','text/plain','text heuristic'
    except UnicodeError: pass
    return '', 'application/octet-stream','unknown'

def metadata_names(value):
    """Handle ID-to-name, name-to-ID, and record-style metadata."""
    stack=[value]
    while stack:
        item=stack.pop()
        if isinstance(item,list): stack.extend(item)
        elif isinstance(item,dict):
            ident=next((item.get(k) for k in ('id','file_id','asset_pointer','asset_id') if isinstance(item.get(k),str)),None)
            name=next((item.get(k) for k in ('original_filename','filename','file_name','name') if isinstance(item.get(k),str)),None)
            if ident and name: yield ident,name
            for k,v in item.items():
                if isinstance(v,str):
                    if file_keys(k) and not file_keys(v): yield k,v
                    elif file_keys(v) and not file_keys(k): yield v,k
                elif isinstance(v,dict) and file_keys(k):
                    n=next((v.get(x) for x in ('original_filename','filename','file_name','name') if isinstance(v.get(x),str)),None)
                    if n: yield k,n
                if isinstance(v,(dict,list)): stack.append(v)

def content_parts(msg):
    content = msg.get('content') or {}
    if isinstance(content, str): return [content], []
    if not isinstance(content, dict): return [], []
    parts = content.get('parts')
    if not isinstance(parts, list): parts = [content.get('text') or content.get('result') or '']
    texts, assets = [], []
    for part in parts:
        if isinstance(part, str): texts.append(part)
        elif isinstance(part, dict):
            if isinstance(part.get('text'), str): texts.append(part['text'])
            pointer = part.get('asset_pointer') or part.get('file_id') or part.get('image_url')
            if isinstance(pointer, str): assets.append({'id':pointer, 'name': part.get('name') or part.get('content_type') or 'Attachment'})
            elif not part.get('text'): texts.append('[%s]' % (part.get('content_type') or 'Non-text content'))
    metadata = msg.get('metadata') or {}
    if isinstance(metadata, dict):
        attachments = metadata.get('attachments') or []
        if isinstance(attachments, list):
            for a in attachments:
                if isinstance(a, dict):
                    pointer = a.get('id') or a.get('file_id') or a.get('asset_pointer')
                    if isinstance(pointer, str): assets.append({'id':pointer,'name':a.get('name') or 'Attachment'})
    return texts, assets

def extract_messages(conv, branch=None):
    mapping = conv.get('mapping')
    if isinstance(mapping, dict) and mapping:
        def node(k):
            n = mapping.get(k); return n if isinstance(n, dict) else {}
        tips = [k for k in mapping if not node(k).get('children')]
        current = conv.get('current_node')
        if current not in mapping: current = max(tips or list(mapping), key=lambda k: timestamp((node(k).get('message') or {}).get('create_time')) if isinstance(node(k).get('message'),dict) else 0)
        selected = branch if branch in mapping else current
        path, seen = [], set()
        while isinstance(selected, str) and selected in mapping and selected not in seen:
            seen.add(selected); n = node(selected); path.append((selected,n.get('message'))); selected = n.get('parent')
        raw = list(reversed(path))
        branches = [current] + [k for k in tips if k != current]
    else:
        raw = conv.get('messages') or []
        if not isinstance(raw, list): raw = []
        raw = [(str(i),m) for i,m in enumerate(raw)]
        branches = []
    return visible_messages(raw), branches

def visible_messages(raw):
    messages = []
    for node_id,m in raw:
        if not isinstance(m, dict): continue
        author = m.get('author') or {}
        role = (author.get('role') if isinstance(author,dict) else author) or m.get('role') or 'unknown'
        metadata = m.get('metadata') or {}
        if role not in ('user','assistant') or (isinstance(metadata,dict) and metadata.get('is_visually_hidden_from_conversation')): continue
        texts, assets = content_parts(m)
        if not texts and isinstance(m.get('content'),str): texts = [m['content']]
        text = '\n'.join(t for t in texts if t)
        if text or assets: messages.append({'node_id':node_id,'role':role,'text':text,'date':date(m.get('create_time')),'assets':assets})
    return messages

def all_messages(conv):
    mapping=conv.get('mapping')
    if isinstance(mapping,dict) and mapping: return visible_messages((k,n.get('message')) for k,n in mapping.items() if isinstance(n,dict))
    return extract_messages(conv)[0]

def conversations_in(value):
    if isinstance(value,list):
        yield from (v for v in value if isinstance(v,dict) and ('mapping' in v or 'messages' in v))
    elif isinstance(value,dict):
        if 'mapping' in value or 'messages' in value: yield value
        elif isinstance(value.get('conversations'), (list,dict)): yield from conversations_in(value['conversations'])
        else: yield from (v for v in value.values() if isinstance(v,dict) and ('mapping' in v or 'messages' in v))

class Archive:
    def __init__(self, path, name=None, owned=False):
        self.path, self.name, self.owned = path, name or pathlib.Path(path).name, owned
        self.zip = zipfile.ZipFile(path)
        try:
            self.infos = [i for i in self.zip.infolist() if not i.is_dir()]
            self.files = [{'id':k,'name':i.filename,'size':i.file_size,'category':category(i.filename)} for k,i in enumerate(self.infos)]
            self.convs, self.index, self.warnings, self.assets = [], [], [], {}
            self.names=collections.defaultdict(set)
            asset_matches=collections.defaultdict(set)
            for f in self.files:
                for key in file_keys(f['name']): asset_matches[key].add(f['id'])
                if pathlib.PurePosixPath(f['name']).name.lower()=='conversation_asset_file_names.json':
                    try:
                        if f['size']<=32*1024**2:
                            with self.zip.open(self.infos[f['id']]) as stream:
                                for ident,name in metadata_names(json.load(stream)): self.remember_name(ident,name)
                    except Exception as e: self.warnings.append(f'Could not read filename metadata: {e}')
            self.assets={key:next(iter(ids)) for key,ids in asset_matches.items() if len(ids)==1}
            seen = set()
            candidates = [(k,i) for k,i in enumerate(self.infos) if re.fullmatch(r'conversations(?:[-_]\d+)?\.json',pathlib.PurePosixPath(i.filename).name,re.I) or (i.filename.lower().endswith('.json') and '/conversations/' in '/'+i.filename.lower())]
            for k,i in candidates:
                if i.file_size > MAX_JSON:
                    self.warnings.append(f'Skipped unusually large JSON: {i.filename} (over 1 GiB).'); continue
                try:
                    with self.zip.open(i) as stream: data = json.load(stream)
                    for c in conversations_in(data):
                        cid = c.get('conversation_id') or c.get('id')
                        if isinstance(cid,str) and cid in seen: continue
                        if isinstance(cid,str): seen.add(cid)
                        msgs, branches = extract_messages(c)
                        all_msgs=all_messages(c)
                        for m in all_msgs:
                            for asset in m['assets']: self.remember_name(asset['id'],asset['name'])
                        idx = len(self.convs); self.convs.append(c)
                        title = str(c.get('title') or 'Untitled conversation')
                        self.index.append({'id':idx,'title':title,'created':date(c.get('create_time')),'updated':date(c.get('update_time') or c.get('create_time')),'sort':timestamp(c.get('update_time') or c.get('create_time')),'messages':len(msgs),'all_messages':len(all_msgs),'all_search':(title+'\n'+'\n'.join(m['text'] for m in all_msgs)).casefold(),'branches':len(branches),'archived':bool(c.get('is_archived')),'search':(title+'\n'+'\n'.join(m['text'] for m in msgs)).casefold()})
                    del data
                except Exception as e: self.warnings.append(f'Could not fully read {i.filename}: {e}')
            if not self.convs: self.warnings.append('No supported conversation JSON was found. You can still browse files, including any built-in index.html or chat.html (download and open separately).')
            self.prepare_files()
            self.index.sort(key=lambda c:c['sort'],reverse=True)
            self.by_id = {c['id']:c for c in self.index}
        except BaseException:
            self.zip.close(); raise
    def remember_name(self, ident, name):
        name=basename(name)
        if not name or name in ('Attachment','Non-text content','image_asset_pointer','audio_asset_pointer') or file_keys(name): return
        for key in file_keys(ident): self.names[key].add(name)
    def prepare_files(self):
        for f,info in zip(self.files,self.infos):
            stored=basename(f['name']); ext=pathlib.PurePosixPath(stored).suffix.lower()
            names=set().union(*(self.names[k] for k in file_keys(f['name']) if self.assets.get(k)==f['id']))
            original=next(iter(names)) if len(names)==1 else None
            f.update(original_name=original,download_name=original or stored,detected_extension='',detection='extension',mime=mimetypes.guess_type(original or stored)[0] or 'application/octet-stream')
            if ext in ('','.dat','.bin'):
                try: detected,mime,method=detect_format(self.zip,info)
                except Exception: detected,mime,method='', 'application/octet-stream','unknown'
                f.update(detected_extension=detected,detection=method,mime=mime)
                if detected:
                    name=f['download_name']; suffix=pathlib.PurePosixPath(name).suffix.lower()
                    if suffix in ('','.dat','.bin'): f['download_name']=str(pathlib.PurePosixPath(name).with_suffix(detected))
                    elif method=='signature' and suffix!=detected and not (detected=='.jpg' and suffix=='.jpeg'): f['download_name']=name+detected
                elif original: f['mime']=mimetypes.guess_type(original)[0] or 'application/octet-stream'
            f['category']=category(f['download_name'])
    def tree(self,idx,selected=None):
        conv=self.convs[idx]; mapping=conv.get('mapping') or {}
        if not isinstance(mapping,dict) or not mapping: return []
        _,branches=extract_messages(conv)
        active=branches[0]; selected=selected if selected in mapping else active
        def path(k):
            seen=set()
            while isinstance(k,str) and k in mapping and k not in seen:
                seen.add(k); n=mapping[k]; k=n.get('parent') if isinstance(n,dict) else None
            return seen
        active_path,selected_path=path(active),path(selected)
        children=collections.defaultdict(list); roots=[]
        for k,n in mapping.items():
            parent=n.get('parent') if isinstance(n,dict) else None
            if isinstance(parent,str) and parent in mapping and parent!=k: children[parent].append(k)
            else: roots.append(k)
        result=[]; seen=set(); stack=[(k,0) for k in reversed(roots)]
        for fallback in [None,*mapping]:
            if fallback is not None and fallback not in seen: stack.append((fallback,0))
            while stack:
                k,depth=stack.pop()
                if k in seen: continue
                seen.add(k); n=mapping[k]; m=n.get('message') if isinstance(n,dict) else None
                visible=visible_messages([(k,m)])
                label=(visible[0]['role'].capitalize()+': '+(visible[0]['text'] or '[attachment]')[:100]) if visible else 'Internal / empty node'
                result.append(dict(id=k,depth=depth,label=label,active=k in active_path,selected=k in selected_path,tip=k in branches,split=len(children[k])>1))
                stack.extend((child,depth+1) for child in reversed(children[k]))
        return result
    def close(self):
        self.zip.close()
        if self.owned:
            try: os.unlink(self.path)
            except OSError: pass
    def summary(self):
        counts = collections.Counter(f['category'] for f in self.files)
        months = collections.Counter(c['created'][:7] for c in self.index if re.match(r'^\d{4}-\d{2}',c['created']))
        return {'name':self.name,'conversations':len(self.index),'messages':sum(c['messages'] for c in self.index),'all_messages':sum(c['all_messages'] for c in self.index),'files':len(self.files),'size':sum(f['size'] for f in self.files),'categories':dict(counts),'months':dict(sorted(months.items())),'warnings':self.warnings}
    def chat(self, idx, branch=None):
        msgs, branches = extract_messages(self.convs[idx],branch)
        for m in msgs:
            for a in m['assets']:
                keys = re.findall(r'file[-_][A-Za-z0-9]+',a['id'])
                a['file'] = next((self.assets[k.replace('_','-',1)] for k in reversed(keys) if k.replace('_','-',1) in self.assets), None)
                if a['file'] is not None: a['name'] = self.files[a['file']]['download_name']
        return {'title':self.by_id[idx]['title'],'messages':msgs,'branches':branches,'selected':branch if branch in (self.convs[idx].get('mapping') or {}) else (branches[0] if branches else None),'tree':self.tree(idx,branch),'created':self.by_id[idx]['created']}

PAGE = pathlib.Path(__file__).with_name('viewer.html')

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def headers_for(self, status=200, mime='application/json; charset=utf-8', length=None, extra=None):
        self.send_response(status); self.send_header('Content-Type',mime); self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Referrer-Policy','no-referrer'); self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' blob:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        if length is not None: self.send_header('Content-Length',str(length))
        for k,v in (extra or {}).items(): self.send_header(k,v)
        self.end_headers()
    def send_json(self, value, status=200):
        b=json.dumps(value,ensure_ascii=False,default=str).encode(); self.headers_for(status,length=len(b)); self.wfile.write(b)
    def allowed(self):
        # Host and per-session token defend the loopback service against other websites.
        return self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}'
    def do_GET(self):
        if not self.allowed(): return self.send_json({'error':'Invalid host'},403)
        u=urlsplit(self.path); q=parse_qs(u.query)
        if u.path == '/':
            if q.get('token',[''])[0] != TOKEN: return self.send_json({'error':'Open the URL printed by Python.'},403)
            b=PAGE.read_bytes(); self.headers_for(mime='text/html; charset=utf-8',length=len(b)); self.wfile.write(b); return
        if q.get('token',[''])[0] != TOKEN: return self.send_json({'error':'Invalid session'},403)
        try:
            with LOCK:
                a=STATE
                if u.path=='/api/summary': return self.send_json(a.summary() if a else None)
                if not a: return self.send_json({'error':'Open an export first.'},400)
                term=q.get('q',[''])[0].casefold(); offset=max(0,int(q.get('offset',['0'])[0])); limit=100
                if u.path=='/api/chats':
                    scope=q.get('scope',['all'])[0]; order=q.get('order',['new'])[0]; mode=q.get('mode',['active'])[0]
                    rows=[c for c in a.index if term in (c['title'].casefold() if scope=='title' else c['all_search' if mode=='all' else 'search'])]
                    if order=='old': rows.sort(key=lambda c:c['sort'])
                    elif order=='title': rows.sort(key=lambda c:c['title'].casefold())
                    return self.send_json({'total':len(rows),'items':[{k:v for k,v in c.items() if k not in ('search','all_search','sort')} for c in rows[offset:offset+limit]]})
                if u.path=='/api/files':
                    cat=q.get('category',[''])[0]; rows=[f for f in a.files if term in (f['name']+' '+f['download_name']).casefold() and (not cat or f['category']==cat)]
                    rows.sort(key=lambda f:f['name'].casefold())
                    return self.send_json({'total':len(rows),'items':rows[offset:offset+limit]})
                if u.path=='/api/chat': return self.send_json(a.chat(int(q['id'][0]),q.get('branch',[None])[0]))
                if u.path in ('/api/file','/api/download','/api/image'):
                    k=int(q['id'][0]); info=a.infos[k]; f=a.files[k]
                    if u.path=='/api/file':
                        with a.zip.open(info) as s: data=s.read(PREVIEW)
                        ext=pathlib.PurePosixPath(f['download_name']).suffix.lower(); mime=f['mime']
                        image=mime in ('image/png','image/jpeg','image/gif','image/webp','image/bmp','image/avif') and info.file_size<=IMAGE_MAX
                        text=None
                        if ext in ('.txt','.md','.json','.jsonl','.csv','.tsv','.xml','.html','.htm','.log','.py','.js','.css','.yaml','.yml','.sql') or mime.startswith('text/'):
                            text=data.decode('utf-8-sig',errors='replace')
                        return self.send_json({**f,'image':image,'text':text,'truncated':info.file_size>PREVIEW})
                    if u.path=='/api/image':
                        mime=f['mime']
                        if mime not in ('image/png','image/jpeg','image/gif','image/webp','image/bmp','image/avif') or info.file_size>IMAGE_MAX: return self.send_json({'error':'Image preview unavailable'},400)
                        self.headers_for(mime=mime,length=info.file_size)
                    else:
                        name=(basename(info.filename) if q.get('original',['0'])[0]=='1' else f['download_name']) or 'file'; self.headers_for(mime='application/octet-stream',length=info.file_size,extra={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(name,safe='')})
                    with a.zip.open(info) as s: shutil.copyfileobj(s,self.wfile,1024*1024)
                    return
                return self.send_json({'error':'Not found'},404)
        except (BrokenPipeError,ConnectionResetError): pass
        except Exception as e: self.send_json({'error':str(e)},400)
    def do_POST(self):
        global STATE
        if not self.allowed() or self.headers.get('X-Viewer-Token')!=TOKEN or self.headers.get('Origin') not in (None,f'http://127.0.0.1:{self.server.server_port}'):
            return self.send_json({'error':'Invalid session'},403)
        if self.path=='/api/clear':
            with LOCK:
                if STATE: STATE.close(); STATE=None
            return self.send_json({'ok':True})
        if self.path!='/api/upload': return self.send_json({'error':'Not found'},404)
        path=None
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=MAX_UPLOAD: raise ValueError('Choose a ZIP file up to 20 GiB.')
            with tempfile.NamedTemporaryFile(prefix='chatgpt-viewer-',suffix='.zip',delete=False) as out:
                path=out.name; remaining=size
                while remaining:
                    chunk=self.rfile.read(min(1024*1024,remaining))
                    if not chunk: raise ValueError('Upload interrupted.')
                    out.write(chunk); remaining-=len(chunk)
            from urllib.parse import unquote
            a=Archive(path,unquote(self.headers.get('X-File-Name','export.zip')),True)
            with LOCK:
                if STATE: STATE.close()
                STATE=a; path=None
            self.send_json(a.summary())
        except Exception as e: self.send_json({'error':str(e)},400)
        finally:
            if path:
                try: os.unlink(path)
                except OSError: pass

def main():
    global STATE
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('zip',nargs='?',help='Optional path to export ZIP (avoids a temporary copy)'); p.add_argument('--port',type=int,default=8765); p.add_argument('--no-browser',action='store_true'); args=p.parse_args()
    if args.zip: STATE=Archive(args.zip)
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler); url=f'http://127.0.0.1:{server.server_port}/?token={TOKEN}'
    print('ChatGPT Export Viewer\nOpen:',url,'\nPress Ctrl+C to stop.',flush=True)
    if not args.no_browser: webbrowser.open(url)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        server.server_close()
        with LOCK:
            if STATE: STATE.close(); STATE=None

if __name__=='__main__':
    from server_plus import main as main_plus
    main_plus()
