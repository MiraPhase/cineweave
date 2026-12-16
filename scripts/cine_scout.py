"""Public web media intake. Offline editing never needs a login or a crawler."""
from contextlib import closing
from html.parser import HTMLParser
import hashlib
from pathlib import Path
import re
import os
import tempfile
import urllib.parse as url
import urllib.request as net
import ipaddress
import socket
import http.client

from cine_base import MOVIES, PICTURES, ensure, media_info, read_json, save_json, sheet, thumb, rel
LABEL = 'Cineweave/1.0 (single-page editorial research)'
EXTS=(MOVIES | PICTURES) - {'.pic'}
MiB=1024*1024


def allowed(u):
    p=url.urlsplit(u)
    ensure(p.scheme=='https' and p.hostname and p.port in (443,None) and not p.username and not p.password,
           'Use a public HTTPS URL without credentials.')
    ensure(not (set(k.lower() for k in url.parse_qs(p.query)) & {'token','access_token','key','api_key','signature','sig','x-amz-signature','password'}),
           'Use a public stable source, not a private or signed link.')
    for a in socket.getaddrinfo(p.hostname,443,type=socket.SOCK_STREAM):
        ip=ipaddress.ip_address(a[4][0])
        ensure(ip.is_global and not ip.is_multicast,'Only public hosts are accepted.')
    return url.urlunsplit(p._replace(fragment=''))


class PublicRedirect(net.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return super().redirect_request(req,fp,code,msg,headers,allowed(newurl))


def get(u):
    return net.build_opener(PublicRedirect()).open(net.Request(allowed(u),headers={
        'User-Agent':LABEL,'Accept-Encoding':'identity'}),timeout=35)


def extension(u):
    return Path(url.urlsplit(u).path).suffix.lower()


class Listing(HTMLParser):
    """Collect links exposed by a public page. Do not execute scripts."""
    def __init__(self,base):
        super().__init__()
        self.rows={}
        self.base=base
        self.in_title=False
        self.title=''
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='title':
            self.in_title=True
        for k in ['src','href','vurl','poster','data-src','data-original']:
            if not a.get(k):
                continue
            if k=='href' and tag!='a':continue
            u=url.urldefrag(url.urljoin(self.base,a[k]))[0]
            p=url.urlsplit(u)
            if p.scheme!='https' or p.username or p.password:continue
            if not (extension(u) in EXTS or (tag=='video' and k=='src')):continue
            if re.search(r'(?:token|sig|signature|password|api.?key|access.?key|secret|x-amz-credential)=',p.query,re.I):
                continue
            if len(self.rows)>=350:break
            kind='video' if extension(u) in MOVIES or k=='vurl' else 'image'
            self.rows[u]=dict(url=u,origin=self.base,kind=kind,via=k,label=(a.get('alt') or a.get('title') or '')[:128],
                              rights='review',use=False)
    def handle_endtag(self,tag):
        if tag=='title':self.in_title=False
    def handle_data(self,s):
        if self.in_title:self.title+=s.strip()[:256]


def discover(urls,dst):
    doc={'format':'cineweave.leads.1','pages':[],'items':[],'failed':[]}
    seen=set()
    ensure(1<=len(urls)<=16,'Inspect up to 16 public source pages per brief.')
    for u in urls:
        try:
            with closing(get(u)) as f:
                if extension(f.url) in EXTS:
                    page=Listing(u)
                    page.handle_starttag('a',[('href',u)])
                else:
                    ensure('html' in f.headers.get_content_type(),'Expected HTML or direct media.')
                    data=f.read(5*MiB+1)
                    ensure(len(data)<=5*MiB,'Page too large. Use canonical media links.')
                    page=Listing(f.url)
                    page.feed(data.decode(f.headers.get_content_charset() or 'utf-8','replace'))
                    page.close()
            doc['pages'].append(dict(origin=page.base,title=page.title,leads=len(page.rows)))
            for v,row in page.rows.items():
                if v in seen:continue
                row['id']=f'L{len(seen)+1:04}'
                seen.add(v)
                doc['items'].append(row)
        except Exception as e:
            doc['failed'].append(dict(page_index=urls.index(u)+1,reason=str(e)[:180]))
    save_json(dst,doc)
    return dict(output=str(dst),pages=doc['pages'],found=len(doc['items']),failed=doc['failed'])


def collect(manifest,out,budget_mb=512):
    """Download an edited list of public files; isolate and report failures."""
    leads=read_json(manifest)
    ensure(leads.get('format')=='cineweave.leads.1','Expected cineweave.leads.1')
    selected=[i for i in leads['items'] if i.get('use') is True]
    ensure(1<=len(selected)<=128,'Inspect links and mark 1–128 choices with use=true.')
    ensure(1<=budget_mb<=8192,'Choose a 1–8192 MiB total budget.')
    left=budget_mb*MiB
    out=Path(out)
    media=out/'media'
    media.mkdir(parents=True,exist_ok=False)
    seen=set()
    doc={'format':'cineweave.catalog.1','items':[],'failed':[],'duplicates':[]}
    def download():
        nonlocal left
        for j,row in enumerate(selected,1):
            u=row['url']
            suffix=extension(u)
            ident=f'm{j:03}'
            try:
                ensure(suffix in EXTS,'Select a direct file with a recognized suffix.')
                ensure(left>0,'Budget exhausted')
                with tempfile.TemporaryDirectory(dir=out) as d:
                    tmp=Path(d)/('item'+suffix)
                    h=hashlib.sha256()
                    with closing(get(u)) as r, tmp.open('xb') as f:
                        expected=int(r.headers.get('Content-Length',0))
                        ensure(expected<=left,'File is above remaining byte budget.')
                        ensure('text/' not in r.headers.get_content_type(),'Server returned text instead of media.')
                        while True:
                            block=r.read(min(256*1024,left+1))
                            if not block:break
                            left-=len(block)
                            ensure(left>=0,'Byte limit reached.')
                            h.update(block)
                            f.write(block)
                    ensure(not expected or expected==tmp.stat().st_size,'Incomplete response')
                    sha=h.hexdigest()
                    if sha in seen:
                        doc['duplicates'].append(dict(url=u,sha256=sha))
                        continue
                    if row.get('sha256'):
                        ensure(sha==row['sha256'],'Changed file. Inspect before using.')
                    # Require signatures for media containers; reject playlists or HTML.
                    with tmp.open('rb') as b:header=b.read(96)
                    if suffix in MOVIES:
                        ensure(header[4:8] in (b'ftyp',b'moov',b'mdat',b'wide',b'free',b'skip') or
                               header.startswith((b'RIFF',b'\x1aE\xdf\xa3',b'GIF8',b'\0\0\1',b'G@')), 'Unrecognized video signature')
                    info=media_info(tmp)
                    times=[0.] if info['kind']=='image' else [round(t*info['duration'],4) for t in (.12,.5,.85)]
                    stills=[thumb(tmp,t) for t in times]
                    dest=media/(ident+suffix)
                    tmp.rename(dest)
                    seen.add(sha)
                    doc['items'].append(dict(id=ident,file=rel(dest,out),sha256=sha,origin=row.get('origin') or u,
                        rights=row.get('rights','review'),direct_url=u,role=row.get('role',''),note=row.get('note',row.get('label','')),**info))
                    for a,t in zip(stills,times):
                        yield a,f"{ident}   {info['width']}x{info['height']}   {t:.2f}s"
            except Exception as e:
                doc['failed'].append(dict(id=row.get('id',ident),reason=str(e)[:270]))
            finally:
                save_json(out/'catalog.json',doc)
    doc['sheets']=sheet(download(),out/'selects.jpg')
    doc['downloaded_bytes']=budget_mb*MiB-left
    save_json(out/'catalog.json',doc)
    return dict(catalog=str(out/'catalog.json'),usable=len(doc['items']),failed=doc['failed'],
                duplicates=len(doc['duplicates']),bytes=doc['downloaded_bytes'],ok=bool(doc['items']))
