"""Edit mapped visible words while preserving existing HTML markup, never render it."""
from difflib import SequenceMatcher
from bisect import bisect_right
from html import escape, unescape
from html.parser import HTMLParser
import re


class _TextMap(HTMLParser):
    blocks={'div','p','br','li','tr','h1','h2','h3','h4','blockquote','pre','hr'}
    voids={'br','hr','img','meta','link','input','wbr','source','area','base','col'}

    def __init__(self,source):
        if len(source)>100000:raise ValueError('HTML too large')
        super().__init__(convert_charrefs=False)
        self.source=source;self.chars=[];self.locations=[];self.stack=[];self.node=0;self.preformatted=False
        self.starts=[0]
        for match in re.finditer('\n',source):self.starts.append(match.end())
        self.feed(source);self.close()

    def position(self):
        line,column=self.getpos()
        return self.starts[line-1]+column

    def boundary(self):
        if self.chars and not self.chars[-1].isspace():
            self.chars.append('\n');self.locations.append(None)

    def handle_starttag(self,tag,attrs):
        if tag in ('script','iframe','object','embed','form','textarea','input') or any(k.lower().startswith('on') for k,_ in attrs):
            raise ValueError('Active HTML is not editable')
        if tag=='pre' or any(k=='style' and re.search(r'white-space\s*:\s*pre',v or '',re.I) for k,v in attrs):
            self.preformatted=True
        if tag in self.blocks:self.boundary()
        if tag not in self.voids:self.stack.append(tag)

    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag not in self.voids:self.handle_endtag(tag)

    def handle_endtag(self,tag):
        if tag in self.blocks:self.boundary()
        if tag in self.stack:
            self.stack=self.stack[:len(self.stack)-1-self.stack[::-1].index(tag)]

    def add(self,text,start,end=None):
        if any(tag in self.stack for tag in ('head','style')):return
        self.node+=1
        if self.node>5000:raise ValueError('HTML too fragmented')
        for index,char in enumerate(text):
            self.chars.append(char)
            self.locations.append((start if end is not None else start+index,
                end if end is not None else start+index+1,self.node,'a' in self.stack))

    def handle_data(self,data):self.add(data,self.position())

    def entity(self,name,prefix):
        start=self.position();end=start+len(prefix)+len(name)
        if self.source[end:end+1]==';':end+=1
        self.add(unescape(self.source[start:end]),start,end)

    def handle_entityref(self,name):self.entity(name,'&')
    def handle_charref(self,name):self.entity(name,'&#')

    @property
    def text(self):return ''.join(self.chars)


def _canonical(text):return ' '.join(text.split())


def _check_layout(current,proposed,opcodes,new):
    """Only edit words within existing logical lines; never silently lose layout edits."""
    old=list(re.finditer(r'\S+',current))
    before=current.split('\n');after=proposed.split('\n')
    if len(before)!=len(after):raise ValueError('Line layout changes require mailbox editing')
    for a,b in zip(before,after):
        for pattern in (r'^[ \t]*',r'[ \t]*$'):
            if re.search(pattern,a).group()!=re.search(pattern,b).group():
                raise ValueError('Indentation changes cannot be mapped safely')
    breaks_old=[m.start() for m in re.finditer('\n',current)]
    breaks_new=[m.start() for m in re.finditer('\n',proposed)]
    old_line=lambda i:bisect_right(breaks_old,old[i].start())
    new_line=lambda i:bisect_right(breaks_new,new[i].start())
    for op,a,b,c,d in opcodes:
        if op=='equal':
            for i,j in zip(range(a,b),range(c,d)):
                if old_line(i)!=new_line(j):raise ValueError('Word moved between lines')
                if i+1<b and current[old[i].end():old[i+1].start()]!=proposed[new[j].end():new[j+1].start()]:
                    raise ValueError('Whitespace changes cannot be mapped safely')
        else:
            if a<b and old_line(a)!=old_line(b-1):raise ValueError('Edit spans multiple paragraphs')
            if c<d and new_line(c)!=new_line(d-1):raise ValueError('Edit spans multiple paragraphs')
            if a<b and c<d and old_line(a)!=new_line(c):raise ValueError('Changed paragraph layout')


def _update_html(source,current,proposed):
    """Refuse mismatched/ambiguous HTML instead of dropping formatting or links."""
    current=current.replace('\r\n','\n')
    proposed=proposed.replace('\r\n','\n')
    mapped=_TextMap(source)
    if _canonical(mapped.text)!=_canonical(current):
        raise ValueError('Plain and HTML content differ')
    if mapped.preformatted and mapped.text.strip('\n')!=current.strip('\n'):
        raise ValueError('Preformatted HTML and plain layout differ')
    if proposed==current:return source
    old=list(re.finditer(r'\S+',mapped.text));new=list(re.finditer(r'\S+',proposed))
    opcodes=SequenceMatcher(None,[m.group() for m in old],[m.group() for m in new],autojunk=False).get_opcodes()
    _check_layout(current,proposed,opcodes,new)
    edits=[]
    for op,a,b,c,d in opcodes:
        if op=='equal':continue
        replacement=escape(proposed[new[c].start():new[d-1].end()],quote=False).replace('\n','<br>') if c<d else ''
        if a==b:
            if not old:raise ValueError('No HTML insertion anchor')
            anchor=mapped.locations[old[a].start()] if a<len(old) else mapped.locations[old[-1].end()-1]
            if anchor is None or anchor[3]:raise ValueError('Protected HTML insertion anchor')
            start=anchor[0] if a<len(old) else anchor[1]
            edits.append((start,start,replacement+' ' if a<len(old) else ' '+replacement))
            continue
        locations=[v for v in mapped.locations[old[a].start():old[b-1].end()] if v is not None]
        if any(v[3] for v in locations):raise ValueError('Link text changes require mailbox review')
        chunks={}
        for start,end,node,_ in locations:
            first,last=chunks.get(node,(start,end));chunks[node]=(min(first,start),max(last,end))
        for index,(start,end) in enumerate(sorted(chunks.values())):
            edits.append((start,end,replacement if index==0 else ''))
    previous=-1
    for start,end,_ in sorted(edits):
        if start<previous:raise ValueError('Overlapping HTML edits')
        previous=end
    result=source
    for start,end,value in sorted(edits,reverse=True):result=result[:start]+value+result[end:]
    if _canonical(_TextMap(result).text)!=_canonical(proposed):
        raise ValueError('HTML edit could not preserve visible content')
    return result


def update_html(source,current,proposed):
    from app.mail.draft_merge import _diagnostic
    try:
        result=_update_html(source,current,proposed)
    except ValueError as error:
        # Mapper errors are fixed literals; export no arbitrary exception text.
        reasons={'HTML too large','Active HTML is not editable','HTML too fragmented',
            'Line layout changes require mailbox editing','Indentation changes cannot be mapped safely',
            'Word moved between lines','Whitespace changes cannot be mapped safely',
            'Edit spans multiple paragraphs','Changed paragraph layout','Plain and HTML content differ',
            'Preformatted HTML and plain layout differ','No HTML insertion anchor',
            'Protected HTML insertion anchor','Link text changes require mailbox review',
            'Overlapping HTML edits','HTML edit could not preserve visible content'}
        _diagnostic('html_rejected',reason=str(error) if str(error) in reasons else 'unclassified')
        raise
    _diagnostic('html_verified',changed=source!=result)
    return result
