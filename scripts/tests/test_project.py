"""Integration checks. Only temporary, locally generated media are used."""
import contextlib
import io
import json
import math
import shutil
import subprocess as sp
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
from scipy.io.wavfile import write

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cine_base import digest,read_json,save_json,catalog
from cine_plan import plan,choose_cuts,LOOKS
from cine_project import load_project,package
from cine_render import render,verify
from cine_scout import Listing,allowed
from cine_select import selects,match
from cine_plate import plate
from cine_analyze import analyze
from weave import main

class Tools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(prefix="cw-qc-")
        cls.d=Path(cls.tmp.name)/"空 格 & Canvas"
        cls.d.mkdir()
        cls.photos=[]
        rng=np.random.default_rng(129)
        for j,color in enumerate([(36,162,192),(140,21,34),(10,60,90),(201,190,163)]):
            f=cls.d/f'图{j}.png'
            a=np.full((140+j*14,193-j*7,3),color,'uint8')
            a[20:55,12*j:12*j+38]=np.uint8(rng.integers(20,230,(35,38,3)))
            Image.fromarray(a).save(f)
            cls.photos.append(f)
        cls.track=cls.d/'旁白.wav'
        t=np.arange(4*48000)/48000
        write(cls.track,48000,np.float32(.12*np.sin(t*440*math.tau)*np.sin(t*math.tau*5)**2))
        cls.movie=cls.d/'参考 test.mp4'
        sp.run(['ffmpeg','-v','error','-nostdin','-threads','1','-f','lavfi','-i','color=blue:s=144x256:r=24:d=1',
            '-f','lavfi','-i','color=red:s=144x256:r=24:d=1','-f','lavfi','-i','color=green:s=144x256:r=24:d=1',
            '-i',str(cls.track),'-filter_complex','[0:v][1:v][2:v]concat=n=3:v=1:a=0[v]','-map','[v]','-map','3:a:0','-t','3',
            '-c:v','libx264','-threads','1','-c:a','aac','-pix_fmt','yuv420p',str(cls.movie)],check=True)
        cls.ref=cls.d/'analysis/profile.json'
        analyze(cls.movie,cls.ref.parent)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_reference_media_firewall(self):
        for k in ('music','voice','input'):
            with self.subTest(role=k),self.assertRaisesRegex(ValueError,'Reference'):
                plan([self.movie] if k=='input' else self.photos,self.d/'not-used.json',
                    profile=self.ref,**({} if k=='input' else {k:self.movie}))

    def test_exact_reference_with_unequal_shots_and_endcard(self):
        ref=read_json(self.ref)
        ref['shots'][1]['start']=.3
        ref['shots'][2]['start']=2.8
        for a,b in zip(ref['shots'],ref['shots'][1:]):
            a['end']=b['start']
        f=self.d/'locked.json'
        s=self.d/'adjusted.json'
        save_json(s,ref)
        r=plan(self.photos[:2],f,title='落字',seconds=6,fps=25,profile=s,lock_cuts=True)
        p,o,starts,n,w=load_project(f)
        self.assertEqual(starts,[0,15,140])
        self.assertEqual([m['frame'] for m in r['matched']],starts[1:])
        self.assertEqual(n,150)
        self.assertTrue(r['warnings'])
        with self.assertRaisesRegex(ValueError,'count'):
            plan(self.photos,self.d/'not-locked.json',seconds=6,profile=s,lock_cuts=True)
        with self.assertRaisesRegex(ValueError,'reference'):
            plan(self.photos,self.d/'no-ref.json',lock_cuts=True)

    def test_selection_to_ranked_cut(self):
        base=self.d/'素材索引'
        catalog([*self.photos,self.movie],base)
        pool=self.d/'候选'
        result=selects(base/'catalog.json',pool,seconds=3,size=(1080,1920),sample_fps=12)
        self.assertEqual(result['count'],7)
        for method in ['shape','color','motion','contrast']:
            m=match(pool/'selects.json','v05-002',self.d/method,method,limit=2)
            self.assertEqual(len(m['candidates']),2)
            self.assertTrue((self.d/method/'matches.jpg').is_file())
            self.assertNotIn('v05-002',[s['id'] for s in m['candidates']])
        j=self.d/'poolplan.json'
        plan([],j,catalog_file=pool/'selects.json',pick='v01-001,v05-002,v02-001',seconds=1.75,
             size=(144,256),look='rush',silent=True)
        p,*_=load_project(j)
        self.assertIsNone(p['audio'])
        self.assertTrue(1<=p['shots'][1]['in']<2)
        self.assertAlmostEqual(sum(r['frames'] for r in p['shots'])/24,1.75)
        info=render(j,self.d/'竖屏.mp4')
        self.assertIsNone(info['audio'])

    def test_roundtrip_relocation(self):
        f=self.d/'edit.json'
        plan(self.photos[:3],f,seconds=3.5,profile=self.ref,title='音乐',voice=self.track,
             music=self.track,size=(224,160),look='launch',seed=221)
        a=package(f,self.d/'项目临时包')
        dst=self.d/'moved'
        (self.d/'项目临时包').rename(dst)
        g=dst/'project.json'
        p=read_json(g)
        self.assertEqual(a['files'],4)
        self.assertNotIn(str(self.d.drive)+'\\',g.read_text(encoding='utf8'))
        self.assertEqual(p['audio']['music']['file'],p['audio']['voice']['file'])
        info=render(g,dst/'film.mp4',short_side=120)
        self.assertEqual(info['decoded'],84)
        self.assertEqual(info['height'],120)
        self.assertEqual(info['audio']['channels'],2)
        self.assertTrue(math.isfinite(info['audio']['LUFS']))
        self.assertTrue((dst/'film.review/cuts.csv').is_file())
        self.assertEqual(info['reference']['mapped'],info['reference']['still_aligned'])
        with self.assertRaisesRegex(ValueError,'Target exists'):
            render(g,dst/'film.mp4')
        (dst/p['assets']['m001']['file']).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'Source changed'):load_project(g)

    def test_transition_keys_and_source_sound(self):
        f=self.d/'source.json'
        plan([self.movie,self.photos[0]],f,size=(144,256),look='sport',seconds=1.5)
        p=read_json(f)
        p['audio']={'mood':'foley','target_lufs':-17.5}
        n=p['shots'][0]['frames']
        p['shots'][0].update(source_db=-3,speed=1.3,keys=[[0,1,.5,.5,0],[n-1,1.1,.42,.51,-2]])
        p['shots'][1].update(entry={'type':'dissolve','frames':4},note='=HYPERLINK("test")')
        save_json(f,p)
        info=render(f,self.d/'speech.mp4')
        self.assertAlmostEqual(info['audio']['LUFS'],-17.5,delta=1.2)
        self.assertIn("'=HYPERLINK",(self.d/'speech.review/cuts.csv').read_text(encoding='utf-8-sig'))
        self.assertEqual(info['decoded'],36)
        with self.assertRaisesRegex(ValueError,'conflicts'):
            render(f,self.movie,replace=True)

    def test_overlap_never_borrows_the_next_scene(self):
        # Movie is blue for a second, then red. A transition requested right
        # at source_out must never reach the red scene or its audio.
        from cine_mix import samples,SR
        import cv2 as cv
        x=self.d/'blue.png'
        Image.new('RGB',(144,256),'#0000ff').save(x)
        data=self.d/'range.json'
        save_json(data,dict(items=[
            dict(id='one',file=self.movie.name,available=1,grade='clean'),
            dict(id='two',file=x.name,layout='full',entry=dict(type='dissolve',frames=6))]))
        edit=self.d/'boundary.json'
        timing=dict(duration=2,shots=[dict(start=0,end=1),dict(start=1,end=2)])
        ref=self.d/'two.json'
        save_json(ref,timing)
        plan([],edit,catalog_file=data,profile=ref,lock_cuts=True,seconds=2,look='nature',
             size=(144,256),silent=True)
        self.assertEqual(read_json(edit)['shots'][0]['source_out'],1)
        out=self.d/'blue-only.mp4'
        report=render(edit,out)
        self.assertTrue(any('source_out' in a for a in report['warnings']))
        cap=cv.VideoCapture(str(out))
        try:
            reds=[float(cap.read()[1][:,:,2].mean()) for i in range(48)]
        finally:cap.release()
        self.assertLess(max(reds),6)
        # Source audio is cut before atempo, even when a hold extends output.
        a=samples(self.track,.2,1,1.25,.7)
        self.assertGreater(len(a),.32*SR)
        self.assertLess(len(a),.47*SR)
        p=read_json(edit)
        p['shots'][0]['source_out']=.5
        save_json(edit,p)
        with self.assertRaisesRegex(ValueError,'source too short'):load_project(edit)
        p['shots'][0]['tail']='freeze'
        save_json(edit,p)
        self.assertTrue(load_project(edit)[-1])

    def test_invalid_data_preflight(self):
        f=self.d/'invalid.json'
        plan(self.photos,f,seconds=5)
        p=read_json(f)
        for change in [{'frames':False},{'focus':[1,1.21]},{'speed':.2},{'entry':{'type':'slide','frames':7}},
               {'arbitrary':1},{'text':[{'value':'X','start':5,'end':1}]},{'layout':'postercopy'},{'keys':[[0,1,.4,.3,0]]}]:
            b=read_json(f)
            b['shots'][0].update(change)
            bad=self.d/'bad.json'
            save_json(bad,b)
            with self.subTest(case=change),self.assertRaises(ValueError):load_project(bad)
        with self.assertRaises(ValueError):choose_cuts([1]*4,8,3,4)

    def test_visual_plates(self):
        common=dict(format='cineweave.plate.1',size=[240,136],fps=24,frames=12)
        tiles=[dict(file=e.name) for e in self.photos]
        for i,options in enumerate([
          dict(kind='grid',tiles=tiles,grid=[2,2],gap=3,zoom='in'),
          dict(kind='ink',target=[dict(value='弦',size=.4)],count=1600,pattern='ribbon'),
          dict(kind='poster',mode='bounce',words=['拍'],photo=tiles[0]),
          dict(kind='strip',mode='transport',tiles=tiles,words=['按','这段','节奏剪'],markers=[0,.12,.7,1]),
          dict(kind='strip',mode='deck',tiles=tiles,words=['放慢脚步']),
          dict(kind='strip',mode='signature',words=['映序','Cineweave'])]):
            with self.subTest(kind=options['kind'],idx=i):
                f=self.d/f'pl{i}.json'
                save_json(f,{**common,**options})
                info=plate(f,self.d/f'pl{i}.mp4')
                self.assertEqual(info['decoded'],12)
                self.assertIsNone(info['audio'])
                self.assertEqual(info['warnings'],[])

    def test_public_leads(self):
        a=Listing('https://example.org/')
        a.feed('<img src="p.jpg#fragment"><img src="p.jpg"><video vurl="//example.org/a.mp4?e=.mp4"></video><a href="b.jpg?token=skip">x</a><img src="file:///clip.png">')
        self.assertEqual(len(a.rows),2)
        self.assertTrue(all(i['use'] is False for i in a.rows.values()))
        for u in ['https://127.0.0.1/test','http://example.org/a.jpg','https://user:pw@example.org/','https://example.org/a?sig=skip']:
            with self.assertRaises(ValueError):allowed(u)

    def test_all_looks_on_one_edit(self):
        self.assertGreaterEqual(len(LOOKS),12)
        for k in LOOKS:
            f=self.d/(k+'.json')
            with self.subTest(look=k):
                plan(self.photos,f,look=k,title='同一拍',size=(182,324),seconds=3.5)
                p,s,m,n,w=load_project(f)
                self.assertEqual(n,84)
                self.assertFalse(w)
                self.assertEqual(p['notes']['style'],k)
                self.assertTrue(p['audio']['mood'])

if __name__=='__main__':
    unittest.main()
