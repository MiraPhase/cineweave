"""Run with python test_score.py alongside cine_score.py or from the tests folder."""
import json
import tempfile
import unittest
import numpy as np
from scipy.io.wavfile import read

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cine_score import render_score, RECOMMENDED_BPM, SR, FOLEY


class TestScore(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)/"sample.wav"

    def render(self, seconds=3.675, **kw):
        info = render_score(self.path,seconds,**kw)
        json.dumps(info, allow_nan=False)
        rate, audio = read(self.path)
        self.assertEqual(rate,48000)
        self.assertEqual(audio.shape,(round(seconds*SR),2))
        self.assertEqual(audio.dtype,np.int16)
        self.assertTrue(np.all(audio[-1] == 0))
        self.assertLess(np.max(np.abs(audio.astype(float))),27800)
        return info,audio

    def test_voices(self):
        for mood,bpm in RECOMMENDED_BPM.items():
            with self.subTest(mood=mood):
                info,x = self.render(mood=mood)
                self.assertEqual(info["bpm"],bpm)
                if mood=="foley":
                    self.assertFalse(np.any(x))
                else:
                    self.assertGreater(x.std(),500)
                    self.assertGreater((x[:,0]-x[:,1]).std(),100)

    def test_foley(self):
        for kind in FOLEY:
            with self.subTest(kind=kind):
                event = dict(time=.125,kind=kind,pan=-1)
                _,x = self.render(.75,mood="foley",events=[event])
                self.assertFalse(np.any(x[:6000]))
                self.assertFalse(np.any(x[:,1]))
                self.assertGreater(x[:,0].std(),70)
                _,y = self.render(.75,mood="foley",events=[dict(event,gain=.3)])
                self.assertLess(y.std(),.45*x.std())

    def test_reproducible(self):
        opt = dict(bpm=89.5,events=[dict(time=.02,kind="page")])
        info,x = self.render(**opt)
        self.assertEqual(info["bpm"],89.5)
        self.assertTrue(np.array_equal(x,self.render(**opt)[1]))
        self.assertFalse(np.array_equal(x,self.render(**opt,seed=1)[1]))

    def test_limits(self):
        self.render(.05,mood="memory",events=[dict(time=0,kind="hit",gain=2)]*5)
        for kwargs in [dict(duration=0),dict(duration=181),dict(bpm=39),
                       dict(mood="other"),dict(events=[dict(time=1,kind="click")]),
                       dict(events=[dict(time=0,kind="click",pan=1.1)]),
                       dict(events=[dict(time=0,kind="x")])]:
            with self.assertRaises(ValueError):
                render_score(self.path,**{"duration":1,**kwargs})


if __name__=="__main__":
    unittest.main(verbosity=2)
