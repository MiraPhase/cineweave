"""Synthetic local regression tests for cine_analyze. Run python test_analyze.py."""
import json
import subprocess
import tempfile
import unittest
import wave

import cv2 as cv
import numpy as np
from PIL import Image

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cine_analyze import analyze


def fixture(folder):
    video = folder/'motion.avi'
    writer = cv.VideoWriter(str(video),cv.VideoWriter_fourcc(*'MJPG'),24,(192,128))
    rng = np.random.default_rng(91)
    for color in [(130,25,10),(10,160,10),(10,5,185)]:
        frame = np.full((128,192,3),color,np.uint8)
        for x,y in rng.integers([0,0],[192,128],size=(120,2)):
            cv.circle(frame,(int(x),int(y)),int(rng.integers(1,5)),(220,220,220),-1)
        for i in range(48):
            matrix = cv.getRotationMatrix2D((96,64),0,1+.006*i if color[1]==160 else 1)
            if color[0]==130:
                matrix[0,2] = i
            current = cv.warpAffine(frame,matrix,(192,128),borderMode=cv.BORDER_WRAP)
            if color[2]==185 and i==20:
                current[:] = 255
            writer.write(current)
    writer.release()
    a = np.zeros(6*16000,np.float32)
    for i in range(4000,len(a),8000):
        a[i:i+400] = np.sin(np.arange(400)*.4)*np.hanning(400)
    with wave.open(str(folder/'pulses.wav'),'wb') as f:
        f.setparams((1,2,16000,0,'NONE',''))
        f.writeframes((a*25000).astype('<i2').tobytes())
    out = folder/'test.mkv'
    subprocess.run(['ffmpeg','-v','error','-threads','1','-i',str(video),'-i',str(folder/'pulses.wav'),
                    '-c','copy',str(out)],check=True)
    return out


class AnalyzerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def check_profile(self,src,**kw):
        p = analyze(src,self.folder,**kw)
        self.assertEqual(json.loads((self.folder/'profile.json').read_text(encoding='utf8')),p)
        with Image.open(self.folder/'contact.jpg') as im:
            im.verify()
        self.assertEqual(p['shots'][0]['start'],0.)
        self.assertEqual(p['shots'][-1]['end'],p['duration'])
        for s,q in zip(p['shots'],p['shots'][1:]):
            self.assertEqual(s['end'],q['start'])
            self.assertLess(s['start'],s['end'])
        return p

    def test_cuts_flash_motion_audio(self):
        p = self.check_profile(fixture(self.folder))
        cuts = [s['start'] for s in p['shots']]
        print('starts',cuts,'onsets',p['onsets'],'beats',p['beats'],p['audio'])
        print('motion',[s['motion'] for s in p['shots']])
        np.testing.assert_allclose(cuts,[0,2,4],atol=1/24+1e-6)
        self.assertEqual(p['shots'][0]['motion']['direction'],'right')
        self.assertEqual(p['shots'][1]['motion']['scale'],'expanding')
        self.assertEqual(p['audio']['bpm'],120)
        for k in ['onsets','beats']:
            np.testing.assert_allclose(p[k],np.arange(.25,6,.5),atol=.025)

    def test_silence_vertical_limit(self):
        src = self.folder/'vertical.mkv'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=#777777:s=96x160:r=25:d=3',
                         '-f','lavfi','-i','anullsrc=r=16000:cl=mono:d=3','-c:v','ffv1',
                         '-threads','1','-c:a','pcm_s16le',str(src)],check=True)
        p = self.check_profile(src,max_seconds=1.23)
        self.assertEqual((p['width'],p['height'],p['duration']),(96,160,1.23))
        self.assertEqual(len(p['shots']),1)
        self.assertEqual(p['beats']+p['onsets'],[])
        self.assertEqual(p['shots'][0]['motion']['direction'],'unknown')

    def test_near_constant_and_tone(self):
        src = self.folder/'tone.mkv'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',
                         'color=gray:s=100x100:r=25:d=4,noise=alls=2:allf=t',
                         '-f','lavfi','-i','sine=f=300:d=4','-threads','1',
                         '-c:v','ffv1','-c:a','pcm_s16le',str(src)],check=True)
        p = self.check_profile(src)
        self.assertEqual(len(p['shots']),1)
        self.assertEqual(p['beats'],[])
        self.assertLessEqual(len(p['onsets']),1)

    def test_vfr_no_audio(self):
        src = self.folder/'var.mkv'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=red:s=96x160:r=25:d=2',
                         '-f','lavfi','-i','color=blue:s=96x160:r=25:d=2',
                         '-filter_complex',"[0:v][1:v]concat=n=2:v=1:a=0,select='gte(t,2)+not(mod(n,5))'",
                         '-fps_mode','vfr','-c:v','ffv1','-threads','1',str(src)],check=True)
        p = self.check_profile(src)
        self.assertEqual(p['audio']['status'],'absent')
        np.testing.assert_allclose([s['start'] for s in p['shots']],[0,2],atol=.041)
        self.assertAlmostEqual(p['duration'],4,delta=.041)


if __name__ == '__main__':
    unittest.main()
