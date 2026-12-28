"""Offline contract tests. Neither the catalog nor the model may run here."""
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from assethub_backend.http import app


def asset(ref, *products, fields=None, **kw):
    return dict(id=ref, type='image', revision='r', title='', tags=[], links=[],
                shots=[dict(n=1, fields=fields or {}, products=list(products))], **kw)


def point(ref, score=.8, frame=1, revision='r'):
    return dict(id=ref, score=score, frame=frame, revision=revision)


class Discovery(unittest.TestCase):
    def setUp(self):
        self.data = {}
        self.sql = []
        self.pages = []
        self.requests = []
        self.visible = True
        self.catalog = self.enterContext(patch.object(app, 'catalog', side_effect=self.read))
        self.enterContext(patch.object(app, 'rank_vectors', side_effect=self.rank))

    def read(self, ref=0, mode=''):
        if mode == 'visible_batch':
            ids = list(map(int, str(ref).split(':')))
            self.assertLessEqual(len(ids), 100)
            return [self.data[i] for i in ids if i in self.data]
        if mode[0] == 'visible':
            return self.visible
        q = mode[1] if mode[0] == 'relations' else mode[0]
        return dict(total=len(self.sql), items=[self.data[i] for i in self.sql[q.offset:q.offset+q.limit]])

    def rank(self, request):
        self.requests.append(request)
        page = self.pages.pop(0)
        if isinstance(page, Exception):
            raise page
        return dict(points=page, has_more=bool(self.pages))

    def find(self, **opts):
        return app.search_assets(app.Search(**({'mode':'auto'} | opts)))

    def test_independent_filter_and_missing(self):
        self.data = {1:asset(1, dict(item='衬衫')), 2:asset(2, dict(item='衬衫',color='黑色')),
                     3:asset(3, dict(item='衬衫',color='白色'),dict(item='短裤',color='黑色'))}
        self.sql = [2]
        self.pages = [[], [point(1), point(3), point(2,revision='old'),point(99)]]
        out = self.find(item='衬衫', color='黑色', type='image', scope='product', exclude='5')
        self.assertEqual([r['id'] for r in out['items']], [2])
        self.assertEqual([r['id'] for r in out['references']], [1])
        self.assertEqual(out['references'][0]['missing'], ['color'])
        self.assertEqual(out['items'][0]['sources'], ['mysql'])
        self.assertEqual(self.requests[1]['offset'],100)
        for request in self.requests:
            for clause in request['filter']['must'] + request['filter']['must_not']:
                self.assertIn(clause['key'], ('type','asset_id','model','trashed'))
            self.assertTrue(request['cache_only'])

    def test_zero_structured_independent_multiframe(self):
        row = asset(1, dict(color='白色'))
        row['shots'].append(dict(n=2,seconds=5,fields={},products=[dict(color='黑色')]))
        row['type'] = 'video'
        self.data = {1:row}
        self.pages = [[point(1),point(1,.7,2)]]
        out = self.find(color='黑色')
        self.assertEqual(out['items'][0]['frames'][0]['seconds'],5)
        self.assertEqual(out['sql_total'],0)
        self.assertEqual(out['verified_count'],1)
        self.assertTrue(out['projection_difference'])

    def test_visibility_and_failure(self):
        self.visible = False
        self.assertEqual(self.find(semantic='风衣')['status'], 'empty_scope')
        self.assertFalse(self.requests)
        self.visible = True
        self.pages = [PermissionError()]
        self.assertEqual(self.find(semantic='风衣')['status'], 'unavailable')
        self.data = {1:asset(1, dict(item='风衣'))}
        self.sql = [1]
        self.pages = [HTTPException(429,'blocked')]
        out = self.find(item='风衣',allow_external=True)
        self.assertEqual(out['items'][0]['id'],1)
        self.assertIn('budget',out['degraded'])

    def test_cursor_rechecks_visibility_no_extra_encoding(self):
        self.data = {i:asset(i) for i in range(1,4)}
        self.pages = [[point(i) for i in (3,1,2)]]
        out = self.find(semantic='风衣',limit=1)
        self.assertEqual(out['items'],[])
        self.assertEqual(out['references'][0]['id'],1)
        del self.data[2]
        page = self.find(semantic='风衣',limit=1,cursor=out['next_cursor'])
        self.assertEqual(page['references'][0]['id'],3)
        self.assertEqual(len(self.requests),1)
        with self.assertRaises(HTTPException):
            self.find(semantic='裙子',cursor=out['next_cursor'],limit=1)

    def test_style_evidence(self):
        p = dict(trusted=True,source_namespace='shop',style_id='123',item='衬衫',color='白色')
        self.data = {1:asset(1,dict(p,color='黑色'),clues={'x':'目录'}),
                     2:asset(2,p),3:asset(3,dict(p,trusted=False),clues={'x':'目录'}),
                     4:asset(4,dict(p,source_namespace='other')),5:asset(5,dict(p,color='黑色'))}
        self.sql = [2,3,5]
        self.pages = [[point(3),point(4),point(5)]]
        out = self.find(same_style=1,color='白色')
        for key,ref in [('items',2),('suspected',3),('references',4)]:
            self.assertEqual([r['id'] for r in out[key]], [ref])
        self.assertEqual(self.requests[0]['similar'],1)
        self.assertEqual(self.find(same_style=1,color='白色',mode='registered')['total'],1)
        self.assertEqual(len(self.requests),1)

    def test_no_implicit_encoding_on_direct_lookup(self):
        self.data = {1:asset(1,dict(sku='A',trusted=True))}
        self.sql = [1]
        self.assertEqual(self.find(sku='A')['total'],1)
        self.assertEqual(self.find(asset_id=1)['total'],1)
        self.find(mode='exact', query='test')
        self.find(type='image')
        self.assertFalse(self.requests)


    def test_semantic_and_keywords_keep_structured_candidates(self):
        self.data = {1:asset(1,dict(item='衬衫',color='黑色')),
                     2:asset(2,dict(item='衬衫',color='白色'),dict(item='短裤',color='黑色')),
                     3:asset(3,dict(item='衬衫'))}
        self.data[2]['tags'] = ['黑色','衬衫']
        self.sql = [1]
        self.pages = [[point(2),point(3,.01)]]
        out = self.find(semantic='英伦',query='黑色 衬衫')
        self.assertEqual([i['id'] for i in out['items']],[1])
        self.assertFalse(out['references'])

    def test_query_gids_and_object_binding(self):
        product = dict(category_gid='leaf',ancestor_gids=['root','leaf'],
                       attributes=[dict(attribute_gid='a',value_gid='v')])
        self.data = {1:asset(1,product),
                     2:asset(2,dict(product,attributes=[]),dict(attributes=product['attributes']))}
        self.pages = [[point(1),point(2)]]
        with patch('assethub_backend.search.discovery.category_name',return_value='上装'):
            out = self.find(category_gid='root',descendants=True,attributes=['a=v'])
        self.assertEqual([i['id'] for i in out['items']], [1])
        self.assertEqual(self.requests[0]['semantic'], '上装')

    def test_compact_query_binds_color_and_item(self):
        self.data={1:asset(1,dict(item='衬衫',color='黑色')),
                   2:asset(2,dict(item='衬衫',color='白色'),dict(item='短裤',color='黑色'))}
        self.pages=[[point(1),point(2)]]
        result=self.find(query='黑色衬衫')
        self.assertEqual([i['id'] for i in result['items']],[1])
        self.assertEqual(self.requests[0]['semantic'],'黑色 衬衫')

    def test_binding_observed_and_worn(self):
        garment=dict(item='运动鞋',label_brand='耐克',shoe_type='板鞋',upper_height='低帮',color='黑色',model_number='AJ1')
        self.data={1:asset(1),2:asset(2),3:asset(3)}
        self.data[1]['shots'][0]['wearables']=[dict(garment,person=1)]
        self.data[2]['shots'][0]['observations']=[garment]
        self.data[3]['shots'][0]['wearables']=[dict(garment,person=1,color='白色'),dict(garment,person=1,label_brand='3M')]
        self.sql=[1,2,3]
        self.pages=[[point(1),point(2),point(3)]]
        out=self.find(query='耐克黑色低帮板鞋')
        self.assertEqual({i['id'] for i in out['items']},{1,2})
        self.assertIn('耐克',self.requests[-1]['semantic'])
        self.assertEqual(self.find(mode='exact',scope='product',model_number='AJ1')['items'],[])
        self.assertEqual([i['id'] for i in self.find(mode='exact',scope='outfit',label_brand='耐克',color='黑色')['items']],[1])
        self.pages=[[point(2)]]
        related=self.find(same_style=1)
        self.assertFalse(related['items'])
        self.assertIn('visible_model',related['suspected'][0]['relation_evidence'])

    def test_phrase_filters_and_safe_terms(self):
        self.data={1:asset(1,dict(item='衬衫',pattern='格纹',color='黑色'),fields={'背景类型':['白底'],'展示方式':['平铺']})}
        self.pages=[[point(1)]]
        self.assertEqual(self.find(query='白底平铺的黑色格纹衬衫')['items'][0]['id'],1)
        self.assertEqual(self.find(query='白色衬衫',color='黑色')['status'],'conflicting_conditions')
        self.assertEqual(self.find(model_number='GS-123',allow_external=True)['degraded'],['no_safe_target'])
        self.assertEqual(len(self.requests),1)
        self.pages=[[]]
        self.find(label_brand='H&M',allow_external=True)
        self.assertEqual(self.requests[-1]['semantic'],'H&M')

    def test_parsed_query_cursor_is_bound(self):
        self.data={i:asset(i,dict(item='衬衫',color='黑色')) for i in (1,2)}
        self.sql=[1,2]
        self.pages=[[]]
        page=self.find(query='黑色衬衫',limit=1)
        with self.assertRaises(HTTPException) as caught:
            self.find(query='白色衬衫',limit=1,cursor=page['next_cursor'])
        self.assertEqual(caught.exception.status_code,409)

    def test_external_terms_and_scope(self):
        self.data={1:asset(1,dict(item='衬衫'),fields={'风格':['学院']})}
        self.sql=[1]
        self.pages=[[point(1)]]
        out=self.find(query='客户小王 衬衫',allow_external=True)
        self.assertEqual(self.requests[0]['semantic'],'衬衫')
        self.pages=[[point(1)]]
        self.assertFalse(self.find(item='衬衫',style='学院',scope='product')['items'])
        with self.assertRaises(HTTPException):
            app.discovery_search(app.Search(mode='legacy',semantic='test'))

    def test_reference_needs_visual_evidence(self):
        self.data={1:asset(1),2:asset(2,dict(item='衬衫'))}
        self.sql=[2]
        self.pages=[[point(2,.04)]]
        self.assertEqual(self.find(similar=1,item='衬衫')['items'],[])

    def test_manual_links_win_without_discarding_unknowns(self):
        row=asset(1,source='人工校对')
        row['links']=[['衬衫','黑色',1,1]]
        row['shots'][0]['wearables']=[dict(person=1,item='衬衫',color='白色'),dict(person=2,raw_item='未知物品')]
        garments=app.describe(row,app.dictionary())['frames'][0]['outfit']
        self.assertEqual(len(garments),2)
        self.assertEqual(garments[1]['color'],'黑色')
        self.assertEqual(garments[0]['raw_item'],'未知物品')

    def test_same_person_and_components(self):
        self.data = {1:asset(1),2:asset(2)}
        self.data[1]['links'] = [['衬衫','白色',1,1],['短裤','黑色',2,1]]
        self.data[2]['links'] = [['衬衫','白色',1,1],['短裤','黑色',1,1]]
        self.pages = [[point(1),point(2)]]
        out = self.find(wear=['item=衬衫','item=短裤'])
        self.assertEqual([i['id'] for i in out['items']], [2])
        self.data = {3:asset(3,dict(item='套装',components=[dict(item='衬衫',color='白色'),
                                                           dict(item='短裤',color='黑色')]))}
        self.pages = [[point(3)]]
        self.assertFalse(self.find(item='衬衫',color='黑色')['items'])

    def test_grouped_strict_and_minimum(self):
        obj = dict(item='衬衫',trusted=True,style_id='s',source_namespace='store')
        self.data = {1:asset(1,obj),2:asset(2,obj),3:asset(3,dict(item='衬衫'))}
        self.pages = [[point(1),point(2,.92),point(3,.9)]]
        out = self.find(item='衬衫',distinct='style')
        self.assertEqual([i['id'] for i in out['items']], [2,3])
        self.pages = [[point(2),point(3)]]
        out = self.find(same_style=1,strict=True)
        self.assertEqual([i['id'] for i in out['items']], [2])
        self.assertEqual(out['references'],[])
        self.pages = [[point(2),point(3)]]
        out = self.find(same_style=1,min_score=.95)
        self.assertEqual([i['id'] for i in out['items']], [2])
        self.assertFalse(out['references'])

    def test_bounded_and_post(self):
        self.data = {1:asset(1)}
        self.pages = [[point(1)],[],[],[]]
        result = app.discovery_search(app.Search(semantic='本地目标'))
        self.assertEqual(len(self.requests),3)
        self.assertTrue(result['truncated'])
        self.assertEqual(result['references'][0]['group'],'reference')
        self.assertEqual(result['references'][0]['ranks']['vector'],1)

    def test_actual_vector_transport_has_no_structured_filters(self):
        from assethub_backend.index import vectors
        self.data = {1:asset(1,dict(item='衬衫',color='黑色')),2:asset(2,dict(item='衬衫'))}
        self.sql = [1]
        def transport(route, body):
            self.assertEqual(route,'/query')
            self.assertEqual(body['using'],'visual')
            self.assertEqual(body['filter'],dict(must=[dict(key='type',match=dict(value='image'))],
                                                 must_not=[dict(key='trashed',match=dict(value=True))]))
            return dict(points=[dict(id=2001,score=.9,payload=dict(
                asset_id=2,frame=1,model=vectors.sf.EMBED,revision='r'))])
        with patch.object(vectors,'qdrant',side_effect=transport) as sent, \
             patch.object(vectors.sf,'embedding_file') as cache, \
             patch.object(vectors.sf,'embed',return_value=([.5],None)) as embed, \
             patch.object(app,'rank_vectors',side_effect=lambda r:vectors.rank(None,r)):
            cache.return_value.exists.return_value = True
            out = self.find(item='衬衫',color='黑色',type='image',scope='product')
        embed.assert_called_once_with(None,'衬衫 黑色'.encode(),'text',cache_only=True)
        self.assertEqual(sent.call_count,1)
        self.assertEqual(out['items'][0]['id'],1)
        self.assertEqual(out['references'][0]['id'],2)

    def test_sql_continuation(self):
        self.data = {i:asset(i,dict(item='衬衫')) for i in range(1,136)}
        self.sql = list(self.data)
        self.pages = [[point(110)]]
        seen = []
        token = ''
        for _ in range(5):
            out = self.find(item='衬衫',limit=40,cursor=token)
            seen.extend(i['id'] for i in out['items'])
            token = out['next_cursor']
            if not token:
                break
        self.assertEqual(sorted(seen),self.sql)
        self.assertEqual(len(self.requests),1)


class Audit(unittest.TestCase):
    def test_orphan_and_missing(self):
        from assethub_backend.maintenance.audit_vectors import audit, EMBED
        def read(route,body):
            self.assertFalse(body['with_vector'])
            if route == '/scroll':
                return dict(points=[dict(id=1001,payload=dict(asset_id=1,frame=1,model=EMBED,revision='r'))])
            self.assertEqual(route,'')
            self.assertEqual(body['ids'],[2001])
            return []
        rows = {1:dict(deleted='yes',state='ready',status=None,revision='r')}
        tasks = [[dict(ref=2,deleted=None,state='ready',revision='r',task_revision='r',points=1)]]
        result = audit(read,lambda ids: rows,lambda:tasks)
        self.assertEqual(result['sample_asset_ids'],dict(invisible_asset=[1],missing_task=[1],missing_point=[2]))
