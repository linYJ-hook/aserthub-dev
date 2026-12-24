from unittest.mock import patch
import unittest,celery_tasks as tasks,bailian
class WorkerTests(unittest.TestCase):
    @patch('celery_tasks.sync_changes')
    @patch('celery_tasks.s.outbox')
    @patch('celery_tasks.broker')
    def test_wait_without_consuming_jobs(self,broker,outbox,sync):
        broker.return_value.get.return_value=None
        with patch.multiple(bailian,ENGINE='bailian',KEY='',CONSENT=True),patch('celery_tasks.enqueue') as queue:
            tasks.dispatch.run()
            queue.assert_not_called()
    def test_routes(self):
        for task,queue in [('ah.analyse','analysis'),('ah.vector','index'),('ah.reconcile','index')]:
            self.assertEqual(tasks.app.conf.task_routes[task]['queue'],queue)
