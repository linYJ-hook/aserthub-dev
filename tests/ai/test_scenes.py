import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from assethub_backend.analysis import frame_stage, scenes
from assethub_backend.index import vectors
from assethub_backend.providers import bailian


class SceneSampling(unittest.TestCase):
    def test_short_cut_and_vector_replay(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            video = root/'proxy.mp4'
            subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
                'color=blue:r=24:d=1:s=160x120', '-f', 'lavfi', '-i',
                'color=yellow:r=24:d=0.375:s=160x120', '-f', 'lavfi', '-i',
                'color=red:r=24:d=1:s=160x120', '-filter_complex',
                'concat=n=3:v=1:a=0', str(video)], check=True)
            ticks, count, cuts = scenes.detect(video)
            self.assertEqual(cuts, 2)
            self.assertEqual(ticks, [0, 8, 11])
            paths = scenes.render(video, root, ticks)
            frames = [dict(帧=i, 镜头用途=['包装展示']) for i in range(1,4)]
            raw = json.dumps(dict(choices=[dict(message=dict(content=json.dumps(dict(镜头=frames))))]))
            with patch.object(bailian,'engine',return_value='bailian'), patch.object(
                    bailian,'send',return_value=raw), patch.object(bailian.billing,'reserve'), patch.object(
                    bailian.billing,'record'):
                labels = bailian.analyse(None,root/'trial.tags',frames=paths)
            shots = labels['shots']
            self.assertEqual([s['sampling'] for s in shots], [4]*3)
            self.assertEqual([s['seconds'] for s in shots], [0, 1, 1.375])
            asset = dict(id=42,revision='f'*64,shots=shots,type='video',
                         video=str(video),links=[],tags=[])
            frame_stage.retain(root, dict(asset,ref=42), paths)
            reused = frame_stage.reuse(root,asset)
            self.assertEqual([p.name for p in reused],[p.name for p in paths])
            frame_stage.release(root,asset)
            self.assertEqual(frame_stage.reuse(root,asset),[])
            with patch.object(vectors,'media',return_value=video), patch.object(
                    vectors.filmstrip,'save'), patch.object(scenes,'detect',side_effect=AssertionError), patch.object(
                    bailian,'embed',return_value=([1]*1024,None)):
                records = vectors.records(root,asset)
            self.assertEqual([r['payload']['seconds'] for r in records], [0,1,1.375])

    def test_action_and_budget(self):
        still = np.full((8,8,3), 90, dtype='int16')
        self.assertEqual(scenes.choose([still]*32, [], 1), [0])
        changed = still.copy()
        changed[:3,:3] += 80
        self.assertEqual(scenes.choose([still]*5+[changed]*5, [], 1), [0,5])
        ticks = scenes.choose([still]*40, list(range(2,40,2)), 3)
        self.assertEqual(len(ticks), 8)
        self.assertEqual((ticks[0],ticks[-1]), (0,114))

    def test_legacy_and_fallback(self):
        self.assertEqual(scenes.seconds(Path('00000003.jpg')), 1.5)
        with patch.dict(os.environ, AH_SCENE_DETECT='0'):
            self.assertFalse(scenes.enabled())
        with patch.object(scenes, 'detect', side_effect=ValueError):
            self.assertEqual(scenes.extract(None,None), [])
        for ticks in ([], [3,3], [-1], [2,1], list(range(9))):
            with self.assertRaises(ValueError):
                scenes.render(None,None,ticks)
