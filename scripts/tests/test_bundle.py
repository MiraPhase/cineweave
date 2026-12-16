"""Regression checks for linked plate recipes, point correspondence and handles."""
from pathlib import Path
import tempfile
import sys
import unittest
import numpy as np
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from cine_base import save_json, read_json, digest
from cine_project import package, load_project
from cine_bundle import transfer
from cine_render import render
from cine_thread import ThreadTitle

class Rebuild(unittest.TestCase):
    def setUp(self):
        sandbox=tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.root=Path(sandbox.name)
        self.d=self.root/'云 影'
        self.d.mkdir()
        self.base=dict(format='cineweave.plate.1',size=[240,136],fps=24,frames=12)

    def test_nested_recipes_relocate_and_rebuild(self):
        r=self.d
        Image.new('RGB',(172,184),'#5A6A4D').save(r/'leaf.png')
        save_json(r/'one.json',dict(self.base,kind='filament',lines=44,variant=4,target=[dict(value='云',size=.39)]))
        save_json(r/'two.json',dict(self.base,kind='grid',grid=[2,1],tiles=[dict(file='light.mp4'),dict(file='leaf.png')]))
        edit=dict(format='cineweave.1',size=[240,136],fps=24,assets={
            'grid':dict(recipe='two.json'),'light':dict(file='light.mp4',recipe='one.json')},
            shots=[dict(asset='grid',frames=12),dict(asset='light',frames=12)])
        save_json(r/'draft.json',edit)
        a=transfer(r/'draft.json',r/'A',rebuild=True)
        self.assertEqual((a['decoded'],a['recipes'],a['files']),(24,2,3))
        packed=self.root/'portable'
        package(r/'A/project.json',packed)
        self.d.rename(self.root/'moved')
        b=transfer(packed/'project.json',self.root/'B',rebuild=True)
        self.assertEqual(b['sha256'],a['sha256'])
        p=read_json(packed/'project.json')
        f=packed/p['assets']['light']['recipe']
        s=read_json(f)
        s['target'][0]['value']='水'
        save_json(f,s)
        with self.assertRaisesRegex(ValueError,'recipe changed'):load_project(packed/'project.json')
        c=transfer(packed/'project.json',self.root/'C',rebuild=True)
        self.assertNotEqual(c['sha256'],b['sha256'])
        self.assertEqual(digest(self.root/'B/film.mp4'),b['sha256'])

    def test_recipe_cycle_has_no_output(self):
        r=self.d
        save_json(r/'loop.json',dict(self.base,kind='grid',grid=[1,1],tiles=[dict(file='circle.mp4')]))
        p=dict(format='cineweave.1',size=[240,136],fps=24,assets={'cy':dict(file='circle.mp4',recipe='loop.json')},
               shots=[dict(asset='cy',frames=12)])
        save_json(r/'draft.json',p)
        with self.assertRaisesRegex(ValueError,'Cycle'):
            transfer(r/'draft.json',r/'out',rebuild=True)
        self.assertFalse((r/'out').exists())

    def test_same_points_move_from_wire_to_title(self):
        count=1220
        m=ThreadTitle(dict(self.base,target=[dict(value='AB',size=.33)]),[],count)
        x=np.linspace(-109,260,count,dtype='float32')
        y=np.float32(68+np.sin(x*.1)*88)
        a,b=m.coordinates(x,y,0)
        np.testing.assert_allclose(a,x)
        np.testing.assert_allclose(b,y)
        allocation=m.order.copy()
        mid=m.coordinates(x+12,y,.47)
        self.assertGreater(float(np.abs(mid[0]-x).mean()),8)
        f,g=m.coordinates(x+38,y,1)
        np.testing.assert_array_equal(allocation,m.order)
        np.testing.assert_array_equal(np.sort(m.order),np.arange(count))
        np.testing.assert_allclose(f,m.tx,atol=.00005)
        np.testing.assert_allclose(g,m.ty,atol=.00005)

    def test_all_cut_edges_survive_single_frame_shots(self):
        p=dict(format='cineweave.1',size=[240,136],fps=24,shots=[dict(frames=1,bg='#%02x0101'%(20*j)) for j in range(12)]
                 +[dict(frames=3,bg='#fff1f1')])
        save_json(self.d/'one.json',p)
        check=render(self.d/'one.json',self.d/'film.mp4')
        self.assertEqual(check['decoded'],15)
        self.assertEqual(len(check['edge_sheets']),2)
        for f in check['edge_sheets']:self.assertTrue((self.d/'film.review'/f).is_file())

if __name__=='__main__':
    unittest.main()
