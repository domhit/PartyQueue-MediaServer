import sys,unittest,threading,json,http.client
from pathlib import Path
from http.server import ThreadingHTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pqms.cli import Handler
class FakeService:
    running=True
    def __init__(self):self.urls=[];self.order=[]
    def add(self,url):
        if not url.startswith('https://www.youtube.com/watch?v='):raise ValueError('Bad URL')
        self.urls.append(url);return url[-11:]
    def reorder(self,ids):self.order=ids
    def status(self):return {'version':'0.4.0','items':{},'pending_order':self.order}
class ApiTests(unittest.TestCase):
    def setUp(self):
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        self.server.service=FakeService();self.server.api_token='test-secret'
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):self.server.shutdown();self.server.server_close();self.thread.join()
    def request(self,method,path,obj=None,key=None):
        conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
        headers={'Content-Type':'application/json'}
        if key:headers['X-API-Key']=key
        conn.request(method,path,body=json.dumps(obj) if obj is not None else None,headers=headers)
        res=conn.getresponse();code=res.status;body=json.loads(res.read());conn.close();return code,body
    def test_health(self):
        self.assertEqual(self.request('GET','/api/health')[0],200)
    def test_auth_and_add(self):
        obj={'url':'https://www.youtube.com/watch?v=jRGrNDV2mKc'}
        self.assertEqual(self.request('POST','/api/queue',obj)[0],401)
        code,body=self.request('POST','/api/queue',obj,'test-secret')
        self.assertEqual((code,body['id']),(202,'jRGrNDV2mKc'))
    def test_order_and_bad_request(self):
        self.assertEqual(self.request('PUT','/api/queue/order',{'ids':['abc']},'test-secret')[0],200)
        self.assertEqual(self.request('POST','/api/queue',{'url':'invalid'},'test-secret')[0],400)
