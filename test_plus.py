import io,json,os,pathlib,tempfile,unittest,zipfile
from unittest.mock import patch
from archive_plus import Library,Vault
from render_plus import render_markdown,export_chat,math_png
from test_viewer import sample
class PlusTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name);self.p=self.root/'one.zip';sample(self.p);self.v=Vault();self.a=Library(self.v);self.a.add(self.p,'one',owned=False)
    def tearDown(self): self.a.close();self.v.close();self.tmp.cleanup()
    def second(self):
        path=self.root/'two.zip'
        with zipfile.ZipFile(self.p) as z,zipfile.ZipFile(path,'w') as o:
            for name in z.namelist():
                data=z.read(name)
                if name=='conversations.json':
                    c=json.loads(data);c[0]['title']='Updated Python project';c[0]['update_time']=1700000000;c[0]['mapping']['b']['message']['content']['parts']=['New response, email person@example.com'];data=json.dumps(c)
                o.writestr(name,data)
        return path
    def test_merge_and_compare(self):
        self.assertFalse(self.a.add(self.p,'same',owned=False));self.assertTrue(self.a.add(self.second(),'two',owned=False));self.assertEqual(len(self.a.index),1);self.assertEqual(self.a.chat(0)['title'],'Updated Python project');self.assertEqual(self.a.chat(0)['messages'][0]['assets'][0]['file'],9);self.assertTrue(self.a.zip.open(self.a.infos[9]).read().startswith(b'\x89PNG'));self.assertEqual(self.a.compare(*[s['id'] for s in self.a.snapshots])['changed'],['Updated Python project']);self.assertEqual(self.a.analytics()['sensitive_count'],1)
    def test_notes_search_and_branch(self):
        self.v.set_note(self.a.keys[0],{'project':'Testing','tags':['test'],'bookmarks':['b'],'notes':'private'});self.assertEqual(self.a.search({'project':['testing'],'bookmarked':['1']})['total'],1);self.assertEqual(self.a.search({'q':['Old alternative'],'mode':['active']})['total'],0);self.assertEqual(self.a.search({'q':['Old alternative'],'mode':['all']})['total'],1);self.assertEqual(self.a.search({'q':['shared prompt'],'scope':['indexed']})['total'],1);self.assertEqual(self.a.chat(0)['annotation']['notes'],'private')
    def test_vault(self):
        path=self.root/'vault.sqlite';v=Vault(str(path),'test password');a=Library(v);a.add(self.p,'Private export name',owned=False);v.set_note(a.keys[0],{'notes':'Private note xyz'});a.close();v.close();self.assertNotIn(b'Private note xyz',path.read_bytes());self.assertNotIn(b'Private export name',path.read_bytes());self.assertNotIn(b'Active response',path.read_bytes());
        with self.assertRaises(ValueError): Vault(str(path),'wrong password')
        v=Vault(str(path),'test password');a=Library(v)
        for key,name,p in v.restore(): a.add(p,name,key=key,restore=True)
        self.assertEqual(a.chat(0)['annotation']['notes'],'Private note xyz');p=a.sources[0][1].path;a.close();v.close();self.assertFalse(os.path.exists(p))
    def test_render_and_exports(self):
        h=render_markdown('**Bold**\n\n<script>alert(1)</script>\n\n|a|b|\n|-|-|\n|1|2|\n\n$\\frac{x}{y}$\n\n```python\nprint(1)\n```','test');self.assertIn('<strong>Bold</strong>',h);self.assertNotIn('<script>',h);self.assertIn('<table>',h);self.assertIn('class="equation"',h);self.assertIn('Copy code',h);self.assertTrue(math_png(r'\frac{x}{y}').startswith(b'\x89PNG'));d=self.a.chat(0)
        for fmt in ('md','json','csv','html','pdf'): self.assertGreater(len(export_chat(d,fmt)[0]),20)
        self.assertTrue(export_chat(d,'pdf')[0].startswith(b'%PDF'))
    def test_retrieval_with_mock_ollama(self):
        self.assertEqual(self.a.retrieve('shared prompt')[0][1],0)
        def fake(path,payload): return {'embeddings':[[1.,0.] for _ in payload['input']]} if isinstance(payload['input'],list) else {'embeddings':[[1.,0.]]}
        with patch('archive_plus.ollama',side_effect=fake): self.assertEqual(self.a.retrieve('meaning','embed')[0],(1.,0))
if __name__=='__main__':unittest.main()
