"""Process-local resources shared by API, gateway and worker entry points."""
import atexit
from contextlib import contextmanager
import json
import os
import pymysql
from sqlalchemy import event, exc
from sqlalchemy.pool import QueuePool
import urllib3
from assethub_backend.storage import runtime_paths as runtime


def connect():
    cfg=json.loads(runtime.CONFIG.read_text())
    return pymysql.connect(**cfg,charset='utf8mb4',cursorclass=pymysql.cursors.DictCursor,
                           connect_timeout=4,read_timeout=15,write_timeout=15)


def make_pool(size=8,timeout=5):
    pool=QueuePool(connect,pool_size=size,max_overflow=0,timeout=timeout,
                   recycle=900,use_lifo=True,reset_on_return='rollback')
    @event.listens_for(pool,'connect')
    def created(conn,record):
        record.info['pid']=os.getpid()

    @event.listens_for(pool,'checkout')
    def validate(conn,record,proxy):
        if record.info['pid']!=os.getpid():
            record.dbapi_connection=proxy.dbapi_connection=None
            raise exc.DisconnectionError('Worker changed')
        try:
            conn.ping(reconnect=False)
        except (OSError,pymysql.Error) as err:
            raise exc.DisconnectionError('Connection lost') from err
    return pool


pool=make_pool()
http=urllib3.PoolManager(num_pools=4,maxsize=12,block=True)
atexit.register(pool.dispose)
atexit.register(http.clear)


def checkout():
    try:
        return pool.connect()
    except (exc.TimeoutError,exc.InvalidRequestError) as err:
        raise pymysql.OperationalError(1040,'Catalog temporarily busy') from err


@contextmanager
def db(*,readonly=False):
    con=checkout()
    try:
        with con.cursor() as cursor:
            yield cursor
        if not readonly:con.commit()
    except BaseException:
        try:
            con.rollback()
        except BaseException:
            con.invalidate()
        raise
    finally:
        con.close()


def local_request(port,method,path,body=None,headers=None,timeout=15):
    if not path.startswith('/') or path.startswith('//'):
        raise ValueError('Expected local service path')
    try:
        return http.request(method,f'http://127.0.0.1:{port}'+path,body=body,
                            headers=headers,timeout=urllib3.Timeout(connect=2,read=timeout),
                            retries=False,redirect=False,pool_timeout=3,preload_content=True)
    except urllib3.exceptions.HTTPError as err:
        raise OSError('Local service unavailable') from err
