"""Safe Markdown and local export rendering."""
import csv, html, io, json, re, textwrap, threading
from markdown_it import MarkdownIt
from pygments import highlight
from pygments.lexers import get_lexer_by_name, TextLexer
from pygments.formatters import HtmlFormatter
from smart_render import install,mermaid

MATH_LOCK=threading.Lock()
def math_rule(state,silent):
    pos=state.pos; src=state.src; start=next((x for x in ('$$',r'\[',r'\(','$') if src.startswith(x,pos)),None)
    if not start: return False
    close={'$$':'$$',r'\[':r'\]',r'\(':r'\)','$':'$'}[start]; end=src.find(close,pos+len(start))
    if end<0 or end==pos+len(start): return False
    expr=src[pos+len(start):end]
    if len(expr)>500 or (start=='$' and (expr[0].isspace() or expr[-1].isspace() or '\n' in expr or expr[0].isdigit())): return False
    if not silent: token=state.push('local_math','',0); token.content=expr; token.meta={'display':start in ('$$',r'\[')}
    state.pos=end+len(close); return True

def render_math(tokens,idx,options,env):
    from urllib.parse import urlencode
    t=tokens[idx]; src='/api/math?'+urlencode({'expr':t.content,'token':env['token']}); return '<img class="equation'+(' displaymath' if t.meta['display'] else '')+'" src="'+html.escape(src,quote=True)+'" alt="'+html.escape(t.content,quote=True)+'">'
def render_markdown(text,token=''):
    md=MarkdownIt('commonmark',{'html':False,'linkify':False}).enable('table').enable('strikethrough')
    def fence(tokens,idx,options,env):
        t=tokens[idx]; lang=t.info.strip().split()[0] if t.info.strip() else 'text'
        if lang.lower()=='mermaid': return mermaid(t.content)
        try: lexer=get_lexer_by_name(lang)
        except Exception: lexer=TextLexer()
        code=highlight(t.content,lexer,HtmlFormatter(nowrap=True)) if len(t.content)<100000 else html.escape(t.content)
        return '<div class="codeblock"><div class="codebar">'+html.escape(lang)+'<button class="copycode">Copy code</button></div><pre><code>'+code+'</code></pre></div>'
    install(md)
    md.renderer.rules['fence']=fence
    md.renderer.rules['image']=lambda ts,i,o,e: '<span class="muted">[Image: '+html.escape(ts[i].content)+']</span>'
    md.inline.ruler.before('escape','local_math',math_rule); md.renderer.rules['local_math']=render_math
    return md.render(text,{'token':token})
def math_png(expr):
    if len(expr)>500: raise ValueError('Equation too long')
    from matplotlib.mathtext import math_to_image
    out=io.BytesIO()
    with MATH_LOCK: math_to_image('$'+expr+'$',out,dpi=140,format='png',color='#64748b')
    return out.getvalue()
def export_chat(d,fmt):
    title=d['title']; ms=d['messages']; md='# '+title+'\n\n'+'\n\n'.join('## '+m['role']+'\n\n'+m['text']+'\n'+'\n'.join('[Attachment: '+a['name']+']' for a in m['assets']) for m in ms)
    if fmt=='md': return md.encode(),'text/markdown'
    if fmt=='json': return json.dumps(d,ensure_ascii=False,indent=2).encode(),'application/json'
    if fmt=='csv':
        out=io.StringIO(); w=csv.writer(out); w.writerow(['role','date','message','attachments']); safe=lambda v: "'"+v if v.lstrip().startswith(('=','+','-','@','\t','\r')) else v
        for m in ms: w.writerow([m['role'],m['date'],safe(m['text']),safe(', '.join(a['name'] for a in m['assets']))])
        return out.getvalue().encode('utf-8-sig'),'text/csv'
    if fmt=='html': return ('<!doctype html><meta charset="utf-8"><title>'+html.escape(title)+'</title><style>body{max-width:800px;margin:40px auto;font:16px system-ui;padding:20px}pre{white-space:pre-wrap;background:#eee;padding:16px}table{border-collapse:collapse}td,th{border:1px solid #bbb;padding:6px}</style><h1>'+html.escape(title)+'</h1>'+''.join('<h2>'+m['role']+'</h2><pre>'+html.escape(m['text'])+'</pre>' for m in ms)).encode(),'text/html'
    if fmt=='pdf':
        from reportlab.pdfgen import canvas
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        # Built-in Japanese CID font; glyph availability depends on PDF viewer. Other scripts may need a custom font.
        pdfmetrics.registerFont(UnicodeCIDFont('HeiseiKakuGo-W5')); out=io.BytesIO(); c=canvas.Canvas(out,pagesize=A4); width,height=A4; y=height-45
        c.setFont('HeiseiKakuGo-W5',10)
        for line in md.splitlines():
            for piece in textwrap.wrap(line,width=75,replace_whitespace=False) or ['']:
                if y<45: c.showPage(); c.setFont('HeiseiKakuGo-W5',10); y=height-45
                c.drawString(40,y,piece); y-=14
        c.save(); return out.getvalue(),'application/pdf'
    raise ValueError('Unknown export format')
