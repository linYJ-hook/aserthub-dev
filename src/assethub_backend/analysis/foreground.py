"""Conservative color evidence for one isolated product on a neutral studio background."""
from assethub_backend.storage import runtime_paths as runtime
import colorsys,subprocess,statistics

N=112

def sample(raw):
    data=subprocess.run([runtime.CONVERT,'-limit','thread','1','-limit','memory','128MiB',
        'jpeg:-[0]','-resize',f'{N}x{N}!','-colorspace','sRGB','-depth','8','rgb:-'],
        input=raw,check=True,capture_output=True,timeout=6).stdout
    if len(data)!=3*N*N:raise ValueError('preview')
    pix=list(zip(data[::3],data[1::3],data[2::3]))
    edge=[p for i,p in enumerate(pix) if i%N in (0,N-1) or i//N in (0,N-1)]
    bg=tuple(statistics.median(ch) for ch in zip(*edge))
    if min(bg)<215 or max(bg)-min(bg)>10:return {}
    def distance(p):return max(abs(a-b) for a,b in zip(p,bg))
    if sum(distance(p)<12 for p in edge)<len(edge)*.93:return {}
    mask={i for i,p in enumerate(pix) if distance(p)>9 and 0<i%N<N-1 and 0<i//N<N-1}
    comps=[]
    while mask:
        stack=[mask.pop()]
        comp=set(stack)
        while stack:
            i=stack.pop()
            for j in (i-1,i+1,i-N,i+N):
                if j in mask:
                    mask.remove(j)
                    stack.append(j)
                    comp.add(j)
        comps.append(comp)
    if not comps:return {}
    mask=max(comps,key=len)
    if len(mask)<N*N*.12 or len(mask)>N*N*.82 or len(mask)<.85*sum(map(len,comps)):return {}
    core=[pix[i] for i in mask if all(i+o in mask for o in (-2,2,-2*N,2*N,-N-1,N+1))]
    if len(core)<N*N*.07:return {}
    rgb=tuple(int(statistics.median(ch)) for ch in zip(*core))
    support=sum(max(abs(a-b) for a,b in zip(p,rgb))<=32 for p in core)/len(core)
    h,s,v=colorsys.rgb_to_hsv(*rgb)
    return dict(rgb=rgb,hue=round(h*360,1),sat=round(s,3),value=v,support=round(support,3),coverage=round(len(mask)/(N*N),3))

def reconcile(product,stats):
    """Only change a known ambiguous pair with dominant, coherent fabric evidence."""
    p=product.copy()
    if not stats or stats['support']<.72 or product.get('category') not in ('上装','裤装','裙装','外套','鞋履'):
        return p
    if p.get('pattern') in ('拼色','格纹','条纹','动物纹','碎花','波点') or p.get('print_type')=='满版印花':
        return p
    r,g,b=stats['rgb']
    h,s,v=stats['hue'],stats['sat'],stats['value']
    current=p.get('color')
    if current=='米色' and v>=205 and s<.027 and max(r,g,b)-min(r,g,b)<=5:
        p.update(color='白色',shade='纯白')
    elif current=='黑色' and 205<=h<=245 and b-r>=10 and 28<=v<=83 and s>=.25:
        p.update(color='蓝色',shade='藏蓝色')
    elif current=='白色' and v>=210 and 30<=h<=55 and .045<=s<=.15 and r-b>=11:
        p.update(color='米色',shade='米白色')
    elif current=='绿色' and 22<=h<=42 and 60<=v<=160 and s>=.35 and r-g>=12:
        p['color']='棕色'
        p.pop('shade',None)
    elif current=='棕色' and (h<=9 or h>=350) and 95<=v<=190 and s>=.32 and r-g>=30:
        p.update(color='红色',shade='砖红色')
    return p

def evaluate(items,purpose,raw):
    if len(items)!=1 or purpose!='商品展示' or items[0].get('category') not in ('上装','裤装','裙装','外套','鞋履'):
        return items,{}
    try:
        stats=sample(raw)
    except (ValueError,subprocess.SubprocessError,OSError):
        return items,{}
    item=items[0]
    if not stats and item.get('category') in ('上装','外套','裤装','裙装') and item.get('color')=='黑色' and item.get('pattern') not in ('拼色','条纹','格纹','碎花'):
        # Dark fabric with a separate logo can fail the connected-area gate.
        try:
            data=subprocess.run([runtime.CONVERT,'jpeg:-[0]','-resize','64x64!','-depth','8','rgb:-'],input=raw,capture_output=True,check=True,timeout=5).stdout
            pixels=list(zip(data[::3],data[1::3],data[2::3]))
            border=[p for i,p in enumerate(pixels) if i%64 in (0,63) or i//64 in (0,63)]
            center=[p for i,p in enumerate(pixels) if 14<=i%64<50 and 14<=i//64<50]
            if border and sum(min(p)>210 and max(p)-min(p)<14 for p in border)>.9*len(border):
                navy=sum(15<=b<=82 and b-r>=7 and b-g>=5 and b>r*1.22 for r,g,b in center)
                if navy>.6*len(center):
                    return [dict(item,color='蓝色',shade='藏蓝色')],dict(navy=navy/len(center))
        except (OSError,subprocess.SubprocessError):pass
    if item.get('category')=='鞋履' and item.get('color') in ('白色','米色'):
        try:
            # Exclude saturated backgrounds, dark outsole and blown white highlights.
            data=subprocess.run([runtime.CONVERT,'jpeg:-[0]','-resize','96x96!','-gravity','center','-crop','68x68+0+0','-depth','8','rgb:-'],input=raw,capture_output=True,check=True,timeout=5).stdout
            light=[r-b for r,g,b in zip(data[::3],data[1::3],data[2::3])
                   if min(r,g,b)>=165 and max(r,g,b)<248 and max(r,g,b)-min(r,g,b)<40 and abs(r-g)<20]
            if len(light)>900:
                warm=sum(x>=14 for x in light)/len(light)
                if warm>.72:return [dict(item,color='米色',shade='米白色')],dict(stats,warm=warm)
                if sum(abs(x)<=5 for x in light)>.8:return [dict(item,color='白色',shade='纯白')],dict(stats,warm=warm)
        except (OSError,subprocess.SubprocessError):pass
    return [reconcile(item,stats)],stats
