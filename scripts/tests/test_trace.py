"""Validate both detected and authored cues, and the difference from hard cuts."""
from pathlib import Path
import sys, unittest, tempfile, subprocess as sp, json
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cine_base import read_json,save_json,digest
from cine_flow import flow,guide
from cine_trace import trace,details,curve
from cine_rhythm import measure


class Trace(unittest.TestCase):
    def test_guard_anchors(self):
        p=dict(duration=3.,fps=24,sample_fps=12,frames=36)
        base=dict(format='cineweave.1',fps=24,shots=[dict(frames=72)])
        for times in ([],[0],[25,24],[22,22],[72],[-1]):
            with self.assertRaises(ValueError):
                details(p,dict(base,notes=dict(camera=[dict(frame=f) for f in times])))
        with self.assertRaises(ValueError):
            details(p,dict(base,notes=dict(camera=[dict(frame=24,position=.75)],reference_duration=12,basis='reviewed_visual_events')))
        with self.assertRaises(ValueError):
            measure(dict(base,notes=dict(camera=[dict(frame=24)])))
        plan=dict(base,shots=[dict(frames=24),dict(frames=48)],
                  notes=dict(reference_duration=12,reference_cuts=1,basis='reviewed_visual_events',
                             matched=[dict(frame=24,reference_s=4.)]))
        log=dict(duration=12,shots=[dict(start=0),dict(start=4)])
        with self.assertRaises(ValueError):measure(plan,log)
        self.assertTrue(measure(plan,dict(log,basis='reviewed_visual_events'))['visual'])

    def test_trace_both_modes(self):
        with tempfile.TemporaryDirectory(prefix='运镜 & ') as t:
            root=Path(t)
            v=root/'a #c.mp4'
            # Two clear events in two seconds, one input.
            arr=np.repeat(np.uint8([[15,81,221],[147,28,4],[46,213,48]]),[12,24,12],axis=0)
            data=np.broadcast_to(arr[:,None,None,:],(48,180,320,3)).tobytes()
            sp.run(['ffmpeg','-v','error','-nostdin','-f','rawvideo','-s','320x180','-pix_fmt','rgb24','-framerate','24',
                    '-i','-','-c:v','libx264','-threads','1','-pix_fmt','yuv420p',str(v)],input=data,capture_output=True,check=True)
            report=Path(flow(v,root/'flow')['report'])
            stats=read_json(report)
            self.assertEqual(len(stats['events']),2)
            self.assertEqual(len(curve(stats,report)),24)
            f=root/'first.html'
            info=trace(v,report,f,title='</script><img onerror="bad">')
            self.assertEqual(info['cues'],2)
            self.assertEqual(info['basis'],'events')
            html=f.read_text('utf8')
            self.assertNotIn('/*DATA*/',html)
            self.assertNotIn('</script><img',html)
            self.assertNotIn(str(root),html)
            self.assertNotIn('a #c.mp4',html)
            edit=root/'edit.json'
            save_json(edit,dict(format='cineweave.1',fps=24,shots=[dict(frames=48)],
                      notes=dict(camera=[dict(label='narrow',frame=12),dict(frame=36)])))
            f2=root/'linked.html'
            info=trace(v,report,f2,link=True,edit=edit)
            self.assertEqual(info['basis'],'camera')
            self.assertIn('a%20%23c.mp4',f2.read_text('utf8'))
            with self.assertRaises(ValueError):trace(v,report,f2)
            report.with_name('curve.csv').write_text('invalid',encoding='utf8')
            with self.assertRaises(ValueError):trace(v,report,root/'bad.html')
            stats['source_sha256']='wrong'
            save_json(report,stats)
            with self.assertRaises(ValueError):trace(v,report,root/'bad.html')


if __name__=='__main__':unittest.main()
