import argparse
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import contextlib
import io
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
import eco_map
import eco_log
import eco_verify as check

class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.assets=self.root/'Assets'
        self.assets.mkdir()
        (self.root/'ProjectSettings').mkdir()
        (self.root/'ProjectSettings/ProjectVersion.txt').write_text('6000.7')
    def scan(self):
        with patch.object(eco_map,"folder_for",return_value=self.root):
            return eco_map.update(self.root,False)
    def test_incremental(self):
        a=self.assets/'Item.cs'
        a.write_text('// class Fake\nclass Item: MonoBehaviour {}\n')
        self.assertEqual(self.scan()[0]['Assets/Item.cs']['names'],['Item:MonoBehaviour'])
        with patch.object(eco_map,"inspect",side_effect=AssertionError):
            self.assertFalse(self.scan()[1])
        a.write_text('class NewItem{}')
        self.assertEqual(self.scan()[1],{'Assets/Item.cs':'modified'})
        a.unlink()
        self.assertEqual(self.scan()[1],{'Assets/Item.cs':'removed'})
    def test_meta(self):
        a=self.assets/'Door.prefab'
        a.write_text('%YAML 1.1\nguid: '+'f'*32)
        (self.root/'Library').mkdir()
        (self.root/'Library/Bad.cs').write_text('class Bad{}')
        self.assertEqual(len(self.scan()[0]),1)
        (self.assets/'Door.prefab.meta').write_text('guid: '+'a'*32)
        data,changed=self.scan()
        self.assertTrue(changed)
        self.assertEqual(data['Assets/Door.prefab']['refs'],['f'*32])
        self.assertEqual(data['Assets/Door.prefab']['guid'],'a'*32)
    def test_build(self):
        for text,expected in [('Build completed with a result of \'Failed\'',1),('DisplayProgressNotification: Build Successful',0),('error CS0001: invalid',1),('Build Cancelled',1),('BuildFailedException: fail',1)]:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(eco_log.summarize([text],5),expected)
    def test_guard(self):
        for case in (dict(playMode='playing'),dict(playMode='stopped',sceneDirty=True),dict(playMode='stopped',sceneDirty=False,status='running')):
            with self.assertRaises(ValueError):
                check.idle(lambda *args:case,True)
    def test_reject_empty(self):
        for rows in [[],[dict(FullName='Door',Explicit=True)],[dict(FullName='PlayerTest')]]:
            with self.assertRaises(ValueError):
                check.select(rows,'Assets/Door.cs')
    def test_wrong_run(self):
        with patch.object(check.time,'sleep'):
            with self.assertRaises(ValueError):
                check.poll(lambda *a:dict(id=2,status='completed'),'test',dict(id=1),15)
    def test_incomplete(self):
        def call(group,action,*a):
            if group=='editor':return dict(playMode='stopped',sceneDirty=False)
            if action=='status':return dict(status='no_tests')
            return [dict(status='Skipped')]
        with self.assertRaises(ValueError),contextlib.redirect_stdout(io.StringIO()):
            check.run_tests(call,'editor','test',30)
    def test_unknown_console(self):
        def call(root,group,action,*args):
            if group=='editor':return dict(playMode='stopped',sceneDirty=False)
            if group=='script':return dict(status='up_to_date')
            return {}
        args=argparse.Namespace(filter=None,play_filter=None,auto=False,path=self.root,timeout=20)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(check.verify(args,call,lambda x:0),1)
