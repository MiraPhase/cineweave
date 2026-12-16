"""Move projects without losing the editable plates, or build a fresh version.

Only declared recipe locations are inspected. Inputs are copied, never replaced;
relative links are rewritten within a new directory. No application code is run
from a timeline. The only supported generated files here are Cineweave plates.
"""
from pathlib import Path
import shutil
import tempfile

from cine_base import (PICTURES, MOVIES, digest, ensure, full, media_info,
                       read_json, save_json, rel)
from cine_project import load_project, tracks

def recipe(path):
    ensure(path.is_file() and path.suffix.lower()=='.json' and path.stat().st_size<=4_000_000,
           'Use a local JSON plate recipe under 4 MB')
    p=read_json(path)
    ensure(p.get('format')=='cineweave.plate.1','Expected cineweave.plate.1 at '+path.name)
    ensure(p.get('kind') in ('grid','ink','filament','needle','strip','poster','window'),'Unknown recipe')
    return p


def slots(doc):
    """Every supported source reference in a plate. Never follow prose/URLs in notes."""
    if 'mask' in doc:
        yield doc,'mask'
    for key in ('photo','head'):
        if key in doc:yield doc[key],'file'
    for tile in doc.get('tiles',[]):
        yield tile,'file'


def transfer(file,dest,rebuild=False,draft=False,quality=18):
    ensure(type(quality) is int and 12<=quality<=32,"Use CRF 12-32")
    file=Path(file).resolve(strict=True)
    base=file.parent
    dest=Path(dest).resolve()
    ensure(not dest.exists(),f'Choose a new project directory: {dest}')
    p=read_json(file)
    ensure(p.get('format')=='cineweave.1','Expected cineweave.1')
    ensure('font_file' not in p,'Custom font: check its redistribution terms, remove font_file from a portable copy and document the font.')
    if not rebuild:load_project(file)
    dest.parent.mkdir(parents=True,exist_ok=True)
    assets=p.get('assets',{})
    table={}
    for uid,item in assets.items():
        if 'recipe' in item:
            if item.get('file'):
                old=(base/Path(item['file']).expanduser()).resolve()
                ensure(old not in table,'More than one recipe claims the same file. Use a unique generated file per recipe.')
                table[old]=uid
    copied={}
    finished={}
    pending=set()
    log=[]
    count=0
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix='.cw-project-') as tmp:
        stage=Path(tmp)/'project'
        media=stage/'media'
        media.mkdir(parents=True)
        def link(path,expected=None,visual=True):
            path=Path(path).resolve(strict=True)
            ensure(path.is_file(),f'Missing input: {path.name}')
            if visual:
                ensure(path.suffix.lower() in PICTURES|MOVIES,'Use an image or movie as a plate source')
                media_info(path)
            if path not in copied:
                sig=digest(path)
                output=media/(f'{len(copied)+1:03d}'+path.suffix.lower())
                shutil.copyfile(path,output)
                ensure(sig==digest(output),'Copy mismatch')
                copied[path]=(output,sig)
            new,sig=copied[path]
            ensure(not expected or expected==sig,f'Input changed: {path.name}. Inspect it first and refresh its hash.')
            return new,sig
        def visit(uid):
            nonlocal count
            if uid in finished:return finished[uid]
            ensure(uid not in pending,'Cycle in plate inputs at '+uid)
            pending.add(uid)
            item=assets[uid]
            if 'recipe' in item:
                original=full(base,item['recipe'])
                data=recipe(original)
                count+=1
                ident=count
                path=stage/'recipes'/f'{ident:03d}.json'
                for node,key in slots(data):
                    raw=(original.parent/Path(node[key]).expanduser()).resolve()
                    if raw in table:
                        new,_=visit(table[raw])
                    else:
                        new,_=link(raw)
                    node[key]=rel(new,path.parent)
                save_json(path,data)
                item.update(recipe=rel(path,stage),recipe_sha256=digest(path))
                if rebuild:
                    from cine_plate import plate
                    f=media/f'plate-{ident:03d}.mp4'
                    report=plate(path,f)
                    pair=f,report['sha256']
                    log.extend(str(uid)+': '+s for s in report['warnings'])
                else:
                    pair=link(full(base,item['file']),item.get('sha256'))
            else:
                pair=link(full(base,item['file']),item.get('sha256'))
            f,sig=pair
            item.update(file=rel(f,stage),sha256=sig)
            finished[uid]=pair
            pending.remove(uid)
            return pair
        for uid in assets:visit(uid)
        for key,item in tracks(p.get('audio')):
            f,sig=link(full(base,item['file']),item.get('sha256'),visual=False)
            item.update(file=rel(f,stage),sha256=sig)
        save_json(stage/'project.json',p)
        _,_,starts,frames,warnings=load_project(stage/'project.json')
        result=dict(project=str(dest/'project.json'),files=len(copied)+(count if rebuild else 0),
                    recipes=count,shots=len(starts),frames=frames)
        if rebuild and not draft:
            from cine_render import render
            check=render(stage/'project.json',stage/'film.mp4',quality=quality)
            result.update(movie=str(dest/'film.mp4'),decoded=check['decoded'],sha256=check['sha256'])
            log.extend(check['warnings'])
        result['warnings']=list(dict.fromkeys(log+warnings))
        stage.rename(dest)
    return result
