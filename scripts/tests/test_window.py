"""Exercise the continuous film transport on tiny, unambiguous synthetic color runs."""
from pathlib import Path
import sys, tempfile, unittest, subprocess as sp
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cine_base import read_json,save_json,media_info,digest
from cine_window import timeline,variant_clips,arrange,Excerpt,Window,DEFAULT


def block(root):
    for i,mid in enumerate([(200,18,16),(15,198,16),(16,18,198)],1):
        doc=dict(format='cineweave.1',fps=24,size=[320,180],
               assets={'a':{'file':'one.png'},'b':{'file':str(i)+'.png'},'c':{'file':'three.png'}},
               shots=[dict(frames=k,asset=u) for k,u in zip([13,18,17],'abc')])
        dst=root/f'option-{i}.json'
        save_json(dst,doc)
        data=b''.join(bytes(c)*320*180*n for c,n in [((218,218,29),13),(mid,18),((32,219,225),17)])
        sp.run(['ffmpeg','-nostdin','-v','error','-f','rawvideo','-pix_fmt','rgb24','-s','320x180',
            '-framerate','24','-i','-','-an','-vcodec','libx264','-crf','12','-threads','1',
            '-filter_threads','1','-pix_fmt','yuv420p',str(dst.with_suffix('.mp4'))],input=data,capture_output=True,check=True)
    tiles,cuts,index=variant_clips(root)
    return dict(size=[320,180],frames=576,fps=24,words=['It is','Red','Green','Blue','Edit','A'],
                lead=2,choice=3,slot=index,cuts=cuts,tiles=tiles)


class Transport(unittest.TestCase):
    def test_gesture_windows(self):
        a=timeline(576,None)
        self.assertEqual(a[0],40)
        for marks in ([],[0.3]*12,list(reversed(DEFAULT)),[.11,.132,*DEFAULT[2:]],
                      [*DEFAULT[:4],.274,.3,*DEFAULT[6:]],list(DEFAULT)+[1.0]):
            with self.assertRaises(ValueError):timeline(576,marks)

    def test_time_rail_and_inputs(self):
        with tempfile.TemporaryDirectory(prefix='film ') as t:
            root=Path(t)
            p=block(root)
            self.assertEqual(p['slot'],2)
            self.assertEqual(p['cuts'],[0.,13/24,31/24,2.])
            bad=dict(p,choice=p['lead'])
            with self.assertRaises(ValueError):arrange(bad,root,[])
            f=root/'option-2.json'
            data=read_json(f)
            data['shots'][0].update(move='push')
            save_json(f,data)
            with self.assertRaises(ValueError):variant_clips(root)
            data['shots'][0].pop('move')
            data['shots'][0]['frames']+=1
            save_json(f,data)
            with self.assertRaises(ValueError):variant_clips(root)
            data['shots'][0]['frames']-=1
            save_json(f,data)
            qc=f.with_suffix('.review')/'qc.json'
            qc.parent.mkdir(exist_ok=True)
            save_json(qc,dict(edit_sha256=digest(f),decoded=48,sha256='mismatch'))
            with self.assertRaises(ValueError):variant_clips(root)

    def test_in_and_exclusive_out(self):
        with tempfile.TemporaryDirectory() as t,tempfile.TemporaryFile() as cache:
            root=Path(t)
            p=block(root)
            ledger=[]
            film=Window(p,root,root,ledger,cache)
            self.assertEqual(len(ledger),3)
            for i,excerpt in enumerate(film.clips):
                self.assertEqual(len(excerpt.frames),18)
                for j in range(19):
                    color=excerpt.get(j/18)[90,160,:]
                    self.assertTrue(color[i]>165 and np.sort(color)[1]<40,(i,j,color))
            self.assertEqual(len(film.play.frames),48)
            for j in (0,44,77,87,114,159,198,203,215,245,285,319,350,365,390,473,484,515,555):
                self.assertEqual(film.frame(j).shape,(180,320,3))
            I,J=film.m[8:10]
            self.assertGreater(film.frame(I+1)[76,160,0],190)
            self.assertGreater(film.frame((I+J)//2)[76,160,2],160)
            self.assertLess(film.frame((I+J)//2)[76,160,1],37)
            self.assertGreater(film.frame(J-1)[76,160,1],176)
            for k in range(3):
                src=film.files[k][0]
                p['tiles'][k]['sha256']='bad'
                with self.assertRaises(ValueError):arrange(p,root,[])
                p['tiles'][k]['sha256']=digest(src)


if __name__=='__main__':unittest.main()
