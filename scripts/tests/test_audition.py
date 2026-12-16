"""Explicit editorial roles, duration/overlap constraints and stable alternatives."""
from pathlib import Path
import sys
import unittest
import tempfile
from PIL import Image
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cine_base import digest,read_json,save_json
from cine_audition import audition,layout,bands,varied
from cine_project import load_project
from cine_render import render
from cine_compare import compare,public_url

class Candidates(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        items=[]
        for n,c in enumerate(['#bd6823','#332155','#bd6823','#626262']):
            f=self.root/f'{n}.png'
            Image.new('RGB',(200,166),c).save(f)
            items.append(dict(id=str(n),file=f.name,sha256=digest(f),use=False))
        self.catalog=self.root/'selects.json'
        save_json(self.catalog,dict(items=items))
        self.b=dict(format='cineweave.board.1',size=[192,108],fps=24,look='launch',silent=True,slots=[
            dict(role='origin',choices=['0']),dict(role='detail',choices=['1','2','3'],by='color')])
        self.board=self.root/'board.json'
        self.ref=self.root/'test.json'
        save_json(self.ref,dict(duration=4,shots=[dict(start=0,end=1),dict(start=1,end=4)]))

    def test_visual_sequence_with_locked_cuts(self):
        self.b.update(lock_cuts=True,seconds=2)
        save_json(self.board,self.b)
        result=audition(self.catalog,self.board,self.root/'choices',profile=self.ref)
        self.assertEqual(result['best'],['0','3'])
        q=read_json(result['report'])
        self.assertEqual(q['cuts'],[0,12,48])
        self.assertEqual(len(q['versions']),2)
        # 2 is a duplicate of 0 with a different filename. The search must skip it.
        self.assertTrue(all('2' not in x['ids'] for x in q['versions']))
        cut=self.root/'choices/option-1.json'
        info=render(cut,self.root/'out.mp4')
        self.assertEqual(info['decoded'],48)
        self.assertEqual(info['reference']['still_aligned'],1)
        self.assertIsNone(info['audio'])

    def test_render_and_compare(self):
        self.b.update(seconds=1.5)
        save_json(self.board,self.b)
        folder=self.root/'a & b'
        audition(self.catalog,self.board,folder)
        viewer=self.root/'test.html'
        with self.assertRaisesRegex(ValueError,'Render'):compare(folder,viewer)
        with self.assertRaises(ValueError):compare(folder,viewer,labels=['one'])
        with self.assertRaises(ValueError):compare(folder,viewer,slot=3)
        result=compare(folder,viewer,render_missing=True,labels=['one','two'],title='x</script><img onerror=x>')
        self.assertEqual(result['options'],2)
        self.assertEqual(result['different'],[2])
        self.assertEqual(len(result['rendered']),2)
        text=viewer.read_text('utf8')
        self.assertNotIn('x</script><img',text)
        self.assertNotIn('/*DATA*/',text)
        self.assertIn('a%20%26%20b/option-1.mp4',text)
        with self.assertRaises(ValueError):compare(folder,viewer,render_missing=True)
        result=compare(folder,self.root/'alt.html',render_missing=True)
        self.assertEqual(result['rendered'],[])
        f=folder/'option-1.json'
        j=read_json(f)
        j['name']='changed'
        save_json(f,j)
        with self.assertRaisesRegex(ValueError,'stale'):compare(folder,self.root/'bad.html')

    def test_compare_links_and_shape(self):
        for u in ('javascript:alert(0)','file:///a.jpg','https://example.test@other.test/a','http://test.net','local file'):
            self.assertIsNone(public_url(u))
        self.assertEqual(public_url('https://example.org/a'),'https://example.org/a')
        save_json(self.root/'ranking.json',dict(format='cineweave.audition.1',frames=48,fps=24,cuts=[0,24,48],
                                               versions=[dict(edit='../outside.json',ids=['a','b'])]))
        with self.assertRaisesRegex(ValueError,'file names'):compare(self.root,self.root/'ref.html')

    def test_nonoverlap_and_bad_boards(self):
        self.b['slots'][1]['choices']=['2']
        self.b['seconds']=1.5
        save_json(self.board,self.b)
        with self.assertRaisesRegex(ValueError,'overlapping'):audition(self.catalog,self.board,self.root/'bad')
        self.b['slots'][0]['frames']=12
        with self.assertRaisesRegex(ValueError,'explicit'):layout(self.b,None)
        self.b.pop('seconds')
        self.b['slots'][1]['frames']=24
        self.b['slots'][1]['choices']=[dict(id='3',pose=[[1,.5,.5,0],[1.1,.5,.5,0]])]
        save_json(self.board,self.b)
        p=read_json(self.ref)
        p['source_sha256']=digest(self.root/'3.png')
        save_json(self.ref,p)
        with self.assertRaisesRegex(ValueError,'Reference'):
            audition(self.catalog,self.board,self.root/'ref',profile=self.ref)
        result=audition(self.catalog,self.board,self.root/'free')
        self.assertEqual(result['frames'],36)
        self.assertIn('pose',load_project(self.root/'free/option-1.json')[0]['shots'][1])

    def test_border_hint_and_variety(self):
        a=np.full((140,258,3),165,'uint8')
        b=a.copy()
        b[:17]=b[-17:]=5
        self.assertGreater(bands([b,b])[0],.10)
        self.assertEqual(bands([a,b]),[0.,0.])
        self.assertEqual(varied([(0,(1,1)),(.02,(1,2)),(.075,(2,2))],2)[1][1],(2,2))

if __name__=='__main__':
    unittest.main()
