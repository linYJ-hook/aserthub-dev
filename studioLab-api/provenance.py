"""Read only a bounded sidecar for one explicitly verified NAS file."""
import io
import json
import re
from pathlib import PurePosixPath
from urllib.parse import urlsplit
from shared_original import read_verified

class Limited(io.BytesIO):
    def write(self,data):
        if self.tell()+len(data)>2_000_000:
            raise ValueError('large manifest')
        return super().write(data)

def provenance(root,path):
    file=PurePosixPath(path)
    base=file.parent.parent
    if file.parent.name not in ('images','videos','sku_imgs','sku_images','imgs') or not base.name.isdecimal():
        return {}
    try:
        buf=Limited()
        read_verified(root,str(base/'info.json'),dest=buf)
        data=json.loads(buf.getvalue().decode('utf-8-sig'))
        if not isinstance(data,dict) or not isinstance(data.get('manifest'),list):
            return {}
        if not any(isinstance(m,dict) and str(m.get('file')).replace(chr(92),'/').removeprefix('./')==str(file.relative_to(base)) for m in data['manifest']):
            return {}
        out={'manifest':True}
        for field,key in [('source_product_id','item_id'),('source_shop_id','shop_id'),('source_price','price'),('source_name','name'),('source_url','source_url')]:
            val=data.get(key)
            if type(val) not in (str,int,float):continue
            value=' '.join(str(val).split())
            if not value or len(value)> (2048 if field=='source_url' else 255):continue
            if field=='source_url':
                u=urlsplit(value)
                if u.scheme not in ('http','https') or not u.hostname or u.username:continue
                if u.hostname=='weidian.com' or u.hostname.endswith('.weidian.com'):out['source_type']='weidian'
            out[field]=value
        if re.search('微店|weidian',path,re.I):out['source_type']='weidian'
        return out
    except (OSError,ValueError,RecursionError):
        return {}
