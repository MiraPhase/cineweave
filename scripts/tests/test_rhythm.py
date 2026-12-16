"""Boundary timing, safe captions, and inspection of actual encoded frame IDs."""
import base64
import json
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile
import unittest

import cv2
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cine_base import save_json
from cine_rhythm import measure, rhythm, html


def edit(lengths=(4,3,3), at=4, t=8):
    return dict(format="cineweave.1",name="研究",fps=24,
                shots=[dict(frames=n,note='示例') for n in lengths],
                notes=dict(reference_duration=20,reference_sha256='abc',
                           matched=[dict(frame=at,reference_s=t)]))


def profile():
    return dict(duration=20,source_sha256='abc',shots=[dict(start=t) for t in (0,4,8,16)])


class Timing(unittest.TestCase):
    def test_round_to_closest_frame_and_subset(self):
        info=measure(edit((4,3,4)),profile())
        self.assertEqual(info['rows'][0]['delta'],-.4)
        self.assertIsNone(info['rows'][1]['ref'])
        self.assertEqual(len(info['marks']),3)
        self.assertFalse(measure(edit())['marks'])

    def test_mapping_inside_an_interval(self):
        p=edit((5,4,6,11),9)
        with self.assertRaisesRegex(ValueError,'half a frame'):
            measure(p,profile())
        info=measure(p,profile(),[5,15])
        self.assertEqual(len(info['rows']),1)
        self.assertEqual(info['rows'][0]['index'],2)
        self.assertEqual(info['rows'][0]['delta'],0)
        with self.assertRaisesRegex(ValueError,'boundaries'):
            measure(p,profile(),[5,16])

    def test_stale_evidence(self):
        for p,ref in [(edit(),{**profile(),'source_sha256':'wrong'}),(edit(t=8.1),profile()),
                       (edit(at=3),profile()),(edit(),{**profile(),'duration':21})]:
            with self.assertRaises(ValueError):
                measure(p,ref)
        with self.assertRaises(ValueError):
            measure(edit((10,)))
        with self.assertRaises(ValueError):
            measure(edit([1]*242))

    def test_notes_are_inert(self):
        d=measure(edit())
        d['title']='</script><img src=x onerror=bad()>'
        d['rows'][0]['next']='</script><script>alert(1)</script>'
        result=html(d)
        self.assertNotIn('<script>alert',result)
        self.assertNotIn('<img src=x',result)
        self.assertIn('\\u003c/script\\u003e',result)

    def test_real_frames_and_path(self):
        with tempfile.TemporaryDirectory(prefix='cw 学习 & ') as tmp:
            folder=Path(tmp)
            movie=folder/'影片 #.mp4'
            raw=np.stack([np.full((32,48,3),i*20,np.uint8) for i in range(10)])
            sp.run(['ffmpeg','-v','error','-nostdin','-f','rawvideo','-pix_fmt','rgb24','-s','48x32','-framerate','24',
                    '-i','-','-c:v','libx264','-threads','1','-crf','12','-pix_fmt','yuv420p',str(movie)],
                   input=raw.tobytes(),check=True,capture_output=True)
            cut=folder/'cut.json'
            save_json(cut,edit((4,1,5)))
            target=folder/'查看'/'帧.html'
            rep=rhythm(movie,cut,target,link=True)
            self.assertEqual(rep['frames'],3)
            text=target.read_text('utf8')
            source=re.search(r'id="source">(.*?)</script>',text).group(1)
            data=json.loads(source)
            self.assertTrue(data['movie'].startswith('./../'))
            self.assertIn('%20%23.mp4',data['movie'])
            self.assertNotIn(str(folder),text)
            for n in [3,4,5]:
                buf=base64.b64decode(data['images'][str(n)])
                picture=cv2.imdecode(np.frombuffer(buf,np.uint8),cv2.IMREAD_GRAYSCALE)
                self.assertLess(abs(float(picture.mean())-20*n),4)
            with self.assertRaisesRegex(ValueError,'new .html'):
                rhythm(movie,cut,target)
            save_json(cut,edit((4,1,6)))
            with self.assertRaisesRegex(ValueError,'frame count'):
                rhythm(movie,cut,folder/'wrong.html')


if __name__=='__main__':
    unittest.main()
