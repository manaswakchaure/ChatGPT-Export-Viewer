"""Offline, bounded rendering of a small declarative graphics/HTML subset.
Never executes archived scripts, arbitrary expressions, styles or URLs.
"""
import ast, html, re, operator, math
import xml.etree.ElementTree as ET

LIMIT=100_000
WRAPPERS={'box':'div','card':'div','row':'div','col':'div','grid':'div','grid-item':'div','flow':'div','flow-item':'div','caption':'p','title':'h3','text':'span','bold':'strong','italic':'em','divider':'hr','table':'table','table-row':'tr','table-cell':'td','table-section':'tbody','list':'ul','list-item':'li'}
HTML=set('div span p strong b em i u s del h1 h2 h3 h4 h5 h6 ul ol li table thead tbody tfoot tr td th blockquote pre code br hr details summary figure figcaption'.split())
SVG=set('svg g rect circle ellipse line polyline polygon path text tspan title desc'.split())
ROOTS=set(WRAPPERS)|HTML|{'svg'}
ATTRS=set('viewBox width height x y x1 y1 x2 y2 cx cy r rx ry d points fill stroke stroke-width stroke-linecap stroke-linejoin fill-opacity stroke-opacity opacity font-size font-weight font-family text-anchor dominant-baseline transform preserveAspectRatio dx dy'.split())
ALIASES={'strokeWidth':'stroke-width','strokeLinecap':'stroke-linecap','strokeLinejoin':'stroke-linejoin','fillOpacity':'fill-opacity','strokeOpacity':'stroke-opacity','fontSize':'font-size','fontWeight':'font-weight','fontFamily':'font-family','textAnchor':'text-anchor','dominantBaseline':'dominant-baseline'}
OPS={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv,ast.Mod:operator.mod}

def evaluate(expr,env):
    expr=expr.strip().replace(r'\*','*')
    if len(expr)>500: raise ValueError('Expression too long')
    if expr.startswith('`') and expr.endswith('`'):
        return re.sub(r'\$\{([^{}]+)\}',lambda m:str(evaluate(m[1],env)),expr[1:-1])
    def visit(n,depth=0):
        if depth>20: raise ValueError('Expression nesting')
        v=lambda x:visit(x,depth+1)
        if isinstance(n,ast.Constant) and type(n.value) in (int,float,str,bool): result=n.value
        elif isinstance(n,ast.Name) and n.id in env: result=env[n.id]
        elif isinstance(n,(ast.List,ast.Tuple)) and len(n.elts)<=100: result=[v(e) for e in n.elts]
        elif isinstance(n,ast.Subscript):
            seq,index=v(n.value),v(n.slice)
            if not isinstance(seq,(list,str)) or type(index)!=int or not 0<=index<len(seq): raise ValueError('Index')
            result=seq[index]
        elif isinstance(n,ast.BinOp) and type(n.op) in OPS:
            a,b=v(n.left),v(n.right)
            if type(a) not in (int,float) or type(b) not in (int,float): raise ValueError('Numeric operands only')
            result=OPS[type(n.op)](a,b)
        elif isinstance(n,ast.UnaryOp) and isinstance(n.op,(ast.USub,ast.UAdd)):
            a=v(n.operand)
            if type(a) not in (int,float): raise ValueError('Numeric operand only')
            result=-a if isinstance(n.op,ast.USub) else a
        else: raise ValueError('Unsupported expression')
        if isinstance(result,(int,float)) and (not math.isfinite(result) or abs(result)>1e7): raise ValueError('Number out of range')
        if isinstance(result,str) and len(result)>2000: raise ValueError('String too long')
        return result
    return visit(ast.parse(expr,mode='eval').body)

def brace_end(s,i):
    depth=0; quote=None; escape=False
    for j in range(i,min(len(s),i+3000)):
        c=s[j]
        if quote:
            if escape: escape=False
            elif c=='\\': escape=True
            elif c==quote: quote=None
        elif c in "'\"`": quote=c
        elif c=='{': depth+=1
        elif c=='}':
            depth-=1
            if not depth:return j
    raise ValueError('Unclosed expression')

def expand(source):
    # Parse repetition blocks once. Interpolation never becomes executable code.
    def parse(pos=0,depth=0):
        if depth>12: raise ValueError('Template nesting')
        parts=[]
        while pos<len(source):
            i=source.find('{',pos)
            if i<0: parts.append(('literal',source[pos:]));break
            parts.append(('literal',source[pos:i]));end=brace_end(source,i);expr=source[i+1:end].strip();pos=end+1
            if expr=='/each':
                if not depth: raise ValueError('Unexpected repetition end')
                return parts,pos
            if expr.startswith('#each '):
                m=re.fullmatch(r'#each\s+(.+)\s+as\s+([A-Za-z_]\w*)',expr,re.S)
                if not m: raise ValueError('Unsupported repetition')
                body,pos=parse(pos,depth+1);parts.append(('each',m[1],m[2],body))
            else:
                # Attribute expressions appear as x={...}; quote the value for XML.
                attr=bool(re.search(r'[\w:-]+\s*=\s*$',source[:i]))
                parts.append(('expr',expr,attr))
        if depth: raise ValueError('Unclosed repetition')
        return parts,len(source)
    parts,_=parse();out=[];size=0;steps=0
    def walk(items,env):
        nonlocal size,steps
        for p in items:
            steps+=1
            if steps>10000:raise ValueError('Template too complex')
            if p[0]=='each':
                values=evaluate(p[1],env)
                if not isinstance(values,list) or len(values)>100:raise ValueError('Unsupported repetition values')
                for value in values: walk(p[3],{**env,p[2]:value})
                continue
            if p[0]=='literal': s=p[1]
            else:
                value=evaluate(p[1],env)
                if isinstance(value,list):raise ValueError('Expected scalar')
                s=html.escape(str(value),quote=True)
                if p[2]:s='"'+s+'"'
            size+=len(s)
            if size>LIMIT:raise ValueError('Expanded diagram too large')
            out.append(s)
    walk(parts,{})
    return ''.join(out)

def sanitize(source):
    if len(source)>LIMIT or '<!' in source or '<?' in source:raise ValueError('Unsupported markup')
    source=re.sub(r'\\(?=</?[A-Za-z])','',source)
    source=expand(source) if '{' in source else source
    # Layout attributes are cosmetic; remove them from known wrapper tags.
    # Preserve the tag itself and all SVG geometry.
    source=re.sub(r"""<(box|card|row|col|grid|grid-item|flow|flow-item|caption|bold|italic|divider|table-row|table-cell|table-section|list|list-item)(?=[\s/>])(?:"[^"]*"|'[^']*'|[^>'"])*?>""",lambda m:'<'+m[1]+('/>' if m[0].endswith('/>') else '>'),source)
    root=ET.fromstring(source);count=0
    def walk(el,in_svg=False,depth=0):
        nonlocal count
        count+=1
        if depth>30 or count>2000:raise ValueError('Diagram too complex')
        tag=el.tag.removeprefix('{http://www.w3.org/2000/svg}')
        svg=in_svg or tag=='svg'
        if svg and tag not in SVG:raise ValueError('Unsupported SVG element')
        if not svg and tag not in ROOTS:raise ValueError('Unsupported markup element')
        target=tag if svg else WRAPPERS.get(tag,tag)
        attrs=[]
        if svg:
            for k,v in el.attrib.items():
                k=ALIASES.get(k,k)
                if k not in ATTRS:continue
                if len(v)>16000 or not re.fullmatch(r"[\w\s#.,%()+\-]*",v,flags=re.ASCII):raise ValueError('Unsupported SVG attribute')
                if re.search(r'url\s*\(|javascript|https?',v,re.I):raise ValueError('External SVG references disabled')
                if k in ('fill','stroke') and not re.fullmatch(r'#[a-fA-F0-9]{3,8}|[a-zA-Z]+|(?:rgb|rgba|hsl|hsla)\([\d.,%\s]+\)',v):raise ValueError('Unsupported color')
                if tag=='svg' and k in ('width','height'):continue
                attrs.append(f' {k}="{html.escape(v,quote=True)}"')
            if tag=='svg':attrs.extend([' class="archive-svg"',' role="img"',' aria-label="Archived diagram"'])
        elif tag in WRAPPERS and tag not in HTML:attrs.append(' class="archive-'+tag+'"')
        contents=html.escape(el.text or '')+''.join(walk(c,svg,depth+1)+html.escape(c.tail or '') for c in el)
        if target in ('br','hr'):return '<'+target+'>'
        return '<'+target+''.join(attrs)+'>'+contents+'</'+target+'>'
    return walk(root)

TAG=re.compile(r'\\?<(/?)([A-Za-z][\w-]*)(?=[\s/>])[^<>]*?>',re.S)
def capture(s,start=0):
    """Return a complete candidate root, not surrounding Markdown."""
    m=TAG.match(s,start)
    if not m or m[1] or m[2] not in ROOTS:return None
    if m[0].endswith('/>') or m[2] in ('br','hr'):return m.end()
    root=m[2];depth=1
    for t in TAG.finditer(s,m.end(),min(len(s),start+LIMIT)):
        if t[2]!=root:continue
        if t[1]:depth-=1
        elif not t[0].endswith('/>'):depth+=1
        if depth==0:return t.end()
    return None

def source_panel(source,rendered=None,kind='Visualization'):
    safe=html.escape(source)
    if rendered is None:
        return '<div class="archive-visual"><p class="muted">'+kind+' could not be reconstructed. Original source preserved.</p><details open><summary>Raw source</summary><pre>'+safe+'</pre></details></div>'
    return '<div class="archive-visual">'+rendered+'<details><summary>Raw source</summary><pre>'+safe+'</pre></details></div>'

def render_component(source):
    try:return source_panel(source,sanitize(source))
    except (ValueError,SyntaxError,TypeError,OverflowError,ZeroDivisionError,ET.ParseError,RecursionError):return source_panel(source)

def mermaid(source):
    """Conservative static subset: simple directed flowcharts with text labels."""
    try:
        lines=[x.strip() for x in source.splitlines() if x.strip() and not x.strip().startswith('%%')]
        if not lines or not re.fullmatch(r'(?:graph|flowchart)\s+(?:TD|TB|LR|RL|BT)',lines[0]):raise ValueError()
        labels={};edges=[]
        def parse_node(s):
            m=re.fullmatch(r'([A-Za-z_]\w*)(?:\[([^\[\]]{1,100})\]|\{([^{}]{1,100})\}|\(([^()]{1,100})\))?',s.strip())
            if not m:raise ValueError()
            key=m[1]; label=next((x for x in m.groups()[1:] if x is not None),None)
            if label is not None:labels[key]=label.strip('"')
            else:labels.setdefault(key,key)
            return key
        for line in lines[1:]:
            parts=line.rstrip(';').split('-->');ids=[parse_node(x) for x in parts];edges.extend(zip(ids,ids[1:]))
        if not labels or len(labels)>40 or len(edges)>80:raise ValueError()
        direction=lines[0].split()[-1];horizontal=direction in ('LR','RL');keys=list(labels)
        if direction in ('RL','BT'):keys.reverse()
        pos={k:((20+i*190,20) if horizontal else (20,20+i*85)) for i,k in enumerate(keys)}
        width=40+((len(keys)-1)*190 if horizontal else 0)+150;height=40+((len(keys)-1)*85 if not horizontal else 0)+50
        out=[f'<svg class="archive-svg" viewBox="0 0 {width} {height}" role="img" aria-label="Static flowchart">']
        for a,b in edges:
            x,y=pos[a];u,v=pos[b];x+=75;y+=25;u+=75;v+=25
            if a==b:continue
            dx,dy=u-x,v-y;ratio=min(75/abs(dx) if dx else 1e9,25/abs(dy) if dy else 1e9);x+=dx*ratio;y+=dy*ratio;u-=dx*ratio;v-=dy*ratio
            angle=math.atan2(dy,dx);p=[(u-9*math.cos(angle+t),v-9*math.sin(angle+t)) for t in (-.5,.5)]
            out.append(f'<path d="M{x} {y} L{u} {v} M{p[0][0]} {p[0][1]} L{u} {v} L{p[1][0]} {p[1][1]}" stroke="currentColor" fill="none" opacity=".65"/>')
        for k,(x,y) in pos.items():
            label=labels[k];chunks=[label[i:i+22] for i in range(0,min(44,len(label)),22)]
            out.append(f'<rect x="{x}" y="{y}" width="150" height="50" rx="8" fill="#64748b" fill-opacity=".14" stroke="currentColor"/><text x="{x+75}" y="{y+28 if len(chunks)==1 else y+20}" text-anchor="middle" fill="currentColor" font-size="11">'+''.join(f'<tspan x="{x+75}" dy="{0 if i==0 else 15}">{html.escape(c)}{"…" if i==1 and len(label)>44 else ""}</tspan>' for i,c in enumerate(chunks))+'</text>')
        return source_panel(source,''.join(out)+'</svg>','Mermaid flowchart')
    except (ValueError,TypeError):return source_panel(source,kind='Mermaid diagram')

def install(md):
    def block(state,start,end,silent):
        pos=state.bMarks[start]+state.tShift[start];limit=state.eMarks[end-1];s=state.src[pos:min(limit,pos+LIMIT)]
        if not s.startswith(('<',r'\<')):return False
        stop=capture(s)
        if stop is None:return False
        absolute=pos+stop;line=start
        while line<end and state.eMarks[line]<absolute:line+=1
        if line>=end or state.src[absolute:state.eMarks[line]].strip():return False
        if silent:return True
        token=state.push('archive_component','',0);token.content=s[:stop];token.map=[start,line+1];state.line=line+1;return True
    md.block.ruler.before('html_block','archive_component',block,{'alt':['paragraph','reference','blockquote','list']})
    md.renderer.rules['archive_component']=lambda ts,i,o,e:render_component(ts[i].content)+'\n'
