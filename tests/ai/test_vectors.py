import unittest,tempfile,json,time
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
from assethub_backend.queue import job_service as s
from assethub_backend.index import vectors as v

class VectorTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=patch.object(s,'ROOT',Path(tmp.name))
        root.start()
        self.addCleanup(root.stop)
        config=patch.object(s.sf,'ENGINE','bailian')
        config.start()
        self.addCleanup(config.stop)
        s.init()

    def queued(self):
        path=s.ROOT/'999999.json'
        path.write_text(json.dumps({'ref':999999}))
        s.receive(path)
        s.once(lambda job:'done')
        self.assertEqual(s.status(999999)['vector']['status'],'queued')

    def test_restart_retry(self):
        self.queued()
        with patch.object(v,'index',side_effect=TimeoutError):
            v.once(s.connect,s.ROOT)
        self.assertEqual(s.status(999999)['vector']['status'],'retry')
        with closing(s.connect()) as db,db:
            db.execute("UPDATE vectors SET status='running',due=0")
        s.init()
        with patch.object(v,'index',return_value=('ready','version',2)) as index:
            v.once(s.connect,s.ROOT)
            with closing(s.connect()) as db,db:v.enqueue(db,999999)
            self.assertFalse(v.once(s.connect,s.ROOT))
            index.assert_called_once()
        self.assertEqual(s.status(999999)['vector']['points'],2)
        with patch.object(v,'purge') as purge,patch.object(v,'catalog',return_value=[]):
            v.reconcile(s.connect)
            purge.assert_called_once_with(999999)
        self.assertEqual(s.status(999999)['vector']['status'],'removed')
        with patch.object(v,'catalog',return_value=[{'id':999999,'revision':'version'}]):
            v.reconcile(s.connect)
        self.assertEqual(s.status(999999)['vector']['status'],'queued')

    def test_removed_before_delivery(self):
        a={'id':3,'revision':'x','preview':'file','type':'image'}
        with patch.object(v,'catalog',side_effect=[[a],[]]),patch.object(v,'records',return_value=[{}]),patch.object(v,'qdrant') as db:
            self.assertEqual(v.index(s.ROOT,3,'')[0],'removed')
            self.assertEqual(db.call_args.args[0],'/delete?wait=true')

    def test_video_frames(self):
        a=dict(id=44,revision='v',type='video',video='test.mp4',tags=[],links=[],shots=[
            dict(n=1,fields={'场景':['室内']}),dict(n=2,fields={'场景':['户外']})])
        with patch.object(v,'media'),patch.object(v.keyframes,'extract',side_effect=lambda video,p:[p/'00000000.jpg',p/'00000006.jpg']),patch.object(v.sf,'preview',return_value='YWJj'),patch.object(v.sf,'embed',return_value=([1]*1024,None)):
            rec=v.records(s.ROOT,a)
            self.assertEqual(v.sf.embed.call_count,2)
            self.assertTrue(all(list(r['vector'])==['visual'] for r in rec))
            self.assertEqual([(r['id'],r['payload']['seconds']) for r in rec],[(44001,0),(44002,3)])
    def test_valid(self):
        point={'id':1001,'payload':dict(asset_id=1,frame=1,revision='a',model=v.sf.EMBED)}
        self.assertTrue(v.valid(point,{'1':'a'}))
        self.assertFalse(v.valid(point,{'1':'b'}))
        point['payload']['trashed']=True
        self.assertFalse(v.valid(point,{'1':'a'}))

    def test_end_of_page_before_validation(self):
        req=dict(filter={},limit=1,offset=0,similar=None,semantic='demo')
        stale=dict(id=1001,payload=dict(asset_id=1,frame=1,revision='r',model='old'))
        with patch.object(v.sf,'embedding_file'),patch.object(v,'qdrant',return_value={'points':[stale]}), \
             patch.object(v.sf,'embed',return_value=([.1],None)):
            result=v.rank(s.ROOT,req)
            self.assertEqual(result['points'],[])
            self.assertTrue(result['has_more'])

    def test_image_query_cache(self):
        req=dict(filter={},limit=100,offset=0,similar=None,image='/9j/AA==')
        with patch.object(v.sf,'embedding_file') as cache,patch.object(v,'qdrant',return_value={'points':[]}) as db,patch.object(v.sf,'embed',side_effect=[([0.1]*1024,{}),([0.1]*1024,None)]):
            self.assertFalse(v.rank(s.ROOT,req)['cache_hit'])
            self.assertTrue(v.rank(s.ROOT,req)['cache_hit'])
            self.assertEqual(db.call_count,2)
            for call in db.call_args_list:
                self.assertEqual(call.args[0],'/query')
                self.assertEqual(call.args[1]['using'],'visual')

    def test_text_visual_only(self):
        with patch.object(v.sf,'embedding_file') as cache,patch.object(v,'qdrant',return_value={'points':[]}) as db,patch.object(v.sf,'embed',return_value=([0.1]*1024,None)):
            v.rank(s.ROOT,dict(filter={},limit=100,offset=0,similar=None,semantic='鞋子'))
            db.assert_called_once()
            self.assertEqual(db.call_args.args[1]['using'],'visual')
    def test_metadata_update_never_embeds(self):
        self.queued()
        with patch.object(v,'index',return_value=('ready','v',1)):v.once(s.connect,s.ROOT)
        a=dict(id=999999,revision='v',type='image',tags=['运动鞋'],shots=[dict(n=1,fields={'画面主体':['运动鞋']})])
        with patch.object(v,'catalog',return_value=[a]),patch.object(v,'qdrant') as db,patch.object(v.sf,'embed') as embed:
            def reply(route,body):
                if not route:
                    return [dict(id=999999001,payload=dict(revision='v',projection_hash=v.mc.metadata_digest(v.mc.frame_payloads(a))))]
            db.side_effect=reply
            v.reconcile(s.connect)
            v.reconcile(s.connect)
            self.assertEqual(db.call_count,2)
            route,body=db.call_args_list[0].args
            self.assertEqual(route,'/payload?wait=true')
            self.assertIn(v.mc.match_term('revision','v'),body['filter']['must'])
            self.assertEqual(body['payload']['subject'],['运动鞋'])
            a['shots'][0]['fields']['画面主体']=[]
            v.reconcile(s.connect)
            self.assertEqual(db.call_count,4)
            embed.assert_not_called()
    def test_empty_no_cost(self):
        with patch.object(v,'qdrant',return_value={'count':0}),patch.object(v.sf,'embed') as model:
            self.assertEqual(v.rank(s.ROOT,dict(filter={},similar=None,semantic='运动鞋'))['points'],[])
            model.assert_not_called()
