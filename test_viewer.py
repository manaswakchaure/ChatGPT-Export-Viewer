"""Synthetic regression tests; run python -m unittest -v."""
import base64, io, json, tempfile, unittest, zipfile
from pathlib import Path
from viewer import Archive
PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aL1sAAAAASUVORK5CYII=')
def sample(path):
    def msg(role,text,attachments=None):
        return {'author':{'role':role},'content':{'parts':[text]},'metadata':{'attachments':attachments or []}}
    c={'title':'Branch test','id':'sample','current_node':'b','mapping':{
        'root':{'parent':None,'children':['u'],'message':None},
        'u':{'parent':'root','children':['a','b'],'message':msg('user','Shared prompt',[{'id':'file-Abc','name':'photo.png'}])},
        'a':{'parent':'u','children':[],'message':msg('assistant','Old alternative')},
        'b':{'parent':'u','children':[],'message':msg('assistant','Active response')},
    }}
    doc=io.BytesIO()
    with zipfile.ZipFile(doc,'w') as z:
        z.writestr('[Content_Types].xml','<Types/>');z.writestr('word/document.xml','<doc/>')
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('conversations.json',json.dumps([c]))
        z.writestr('conversation_asset_file_names.json',json.dumps({'file-Def':'report.pdf','file-Ghi':{'filename':'notes.docx'}}))
        z.writestr('file-Abc.dat',PNG);z.writestr('file-Def.dat',b'%PDF-1.4\n');z.writestr('file-Ghi.dat',doc.getvalue());z.writestr('unknown.dat',b'\x00\xfe\x01');z.writestr('text.dat','hello world')
class ViewerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'sample.zip';sample(self.path);self.a=Archive(self.path)
    def tearDown(self): self.a.close();self.temp.cleanup()
    def test_formats(self):
        files={f['name']:f for f in self.a.files}
        for name,ext,download in [('file-Abc.dat','.png','photo.png'),('file-Def.dat','.pdf','report.pdf'),('file-Ghi.dat','.docx','notes.docx'),('unknown.dat','','unknown.dat'),('text.dat','.txt','text.txt')]:
            self.assertEqual(files[name]['detected_extension'],ext);self.assertEqual(files[name]['download_name'],download)
    def test_branches(self):
        d=self.a.chat(0);self.assertEqual(d['branches'],['b','a']);self.assertEqual(d['selected'],'b');self.assertEqual([m['node_id'] for m in d['messages']],['u','b']);self.assertEqual(d['messages'][0]['assets'][0]['name'],'photo.png')
        old=self.a.chat(0,'a');self.assertEqual([m['node_id'] for m in old['messages']],['u','a']);self.assertEqual([m['node_id'] for m in self.a.chat(0,'u')['messages']],['u']);self.assertEqual({n['id'] for n in old['tree'] if n['selected']},{'root','u','a'});self.assertEqual({n['id'] for n in old['tree'] if n['active']},{'root','u','b'})
    def test_unique_messages_and_search(self):
        self.assertEqual(self.a.summary()['messages'],2);self.assertEqual(self.a.summary()['all_messages'],3);self.assertNotIn('old alternative',self.a.index[0]['search']);self.assertIn('old alternative',self.a.index[0]['all_search'])
if __name__=='__main__': unittest.main()
