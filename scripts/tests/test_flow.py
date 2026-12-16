"""Test the distinction between visual events and shot boundaries using synthetic camera work."""
import sys, tempfile, subprocess as sp, unittest
from pathlib import Path
import numpy as np
import cv2 as cv
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cine_flow import flow, guide, activity, detect
from cine_base import read_json,save_json,digest
from cine_plan import plan


class WithinShot(unittest.TestCase):
    def test_drift_and_small_type_change(self):
        a=np.full((180,320,3),244,'u1')
        b=a.copy()
        cv.putText(b,'NOW',(186,92),cv.FONT_HERSHEY_SIMPLEX,.6,(40,20,30),2)
        m=activity(a,b)
        self.assertGreater(m['strength'],.049)
        self.assertGreater(m['center'][0],.55)
        self.assertEqual(activity(a,a+1)['strength'],0.)
        self.assertEqual(detect([activity(a,a)]*8,8,1),[])

    def test_guard(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);m=root/'marks.json'
            save_json(m,dict(format='cineweave.flow.1',duration=2,source_sha256='abc',fps=24,
                events=[dict(id=1,start=0,peak=.5,end=1),dict(id=2,start=.9,peak=1.2,end=2)]))
            for spec in ['1.start','1,1','2,1','1.bad','a','3','1,2.end']:
                with self.assertRaises(ValueError):
                    guide(m,root/'bad.json',spec)
            out=root/'good.json'
            report=guide(m,out,'1,2.start')
            self.assertEqual(report['marks_s'],[.5,.9])
            self.assertEqual(read_json(out)['basis'],'reviewed_visual_events')
            with self.assertRaises(ValueError):
                guide(m,out,'1')

    def test_continuous_camera_with_pause(self):
        with tempfile.TemporaryDirectory(prefix='运镜 ') as t:
            root=Path(t);src=root/'pan.mp4'
            base=np.full((172,392,3),241,'u1')
            rng=np.random.default_rng(4)
            for i in range(220):
                x,y=map(int,rng.integers([0,0],[392,171]))
                cv.circle(base,(x,y),int(rng.integers(2,8)),tuple(map(int,rng.integers(15,209,3))),-1,cv.LINE_AA)
            def frame(i):
                z=min(1,max(0,(i-12)/24))-min(1,max(0,(i-60)/24))
                n=round(56*z*z*(3-2*z))
                return base[:,32+n:320+n]
            raw=np.stack([frame(i) for i in range(96)])
            sp.run(['ffmpeg','-v','error','-nostdin','-f','rawvideo','-pix_fmt','bgr24','-s','288x172','-framerate','24',
                    '-i','-','-c:v','libx264','-threads','1','-crf','12','-pix_fmt','yuv420p',str(src)],
                   input=raw.tobytes(),capture_output=True,check=True)
            report=flow(src,root/'motion',sample_fps=12)
            doc=read_json(report['report'])
            self.assertEqual(doc['source_sha256'],digest(src))
            self.assertEqual(doc['frames'],48)
            self.assertEqual(len(doc['events']),2)
            self.assertEqual([r['motion']['direction'] for r in doc['events']],['left','right'])
            for e,t in zip(doc['events'],[1.,3.]):
                self.assertLess(abs(e['peak']-t),.30)
            self.assertTrue((root/'motion/moves.jpg').exists())
            cue=root/'p.json'
            guide(report['report'],cue,'1,2')
            for i in range(3):
                (root/f's{i}.png').write_bytes(cv.imencode('.png',frame(10+i*9))[1].tobytes())
            plan([root/f's{i}.png' for i in range(3)],root/'edit.json',profile=cue,lock_cuts=True,
                 size=(384,216),fps=24,look='nature',silent=True)
            self.assertEqual(len(read_json(root/'edit.json')['notes']['matched']),2)
            with self.assertRaises(ValueError):
                flow(src,root/'motion')
if __name__=='__main__':unittest.main()
