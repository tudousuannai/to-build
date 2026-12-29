"""Model-space wall and swing candidates in millimetres."""
from math import hypot
from ezdxf.disassemble import recursive_decompose


def wall_strip(first, second, min_width=75, max_width=350):
    """Intersect the spans of two reviewed, nearly parallel faces."""
    a,b=first
    c,d=second
    length=hypot(b[0]-a[0],b[1]-a[1])
    if not length:
        return None
    ux,uy=(b[0]-a[0])/length,(b[1]-a[1])/length
    def local(p):
        x,y=p[0]-a[0],p[1]-a[1]
        return ux*x+uy*y,ux*y-uy*x
    (p,h),(q,k)=sorted((local(c),local(d)))
    lo,hi=max(0,p),min(length,q)
    if hi-lo<100 or abs(h-k)>max(2,(q-p)*.01) or not min_width<=abs(h)<=max_width:
        return None
    def world(t,f):
        v=f*(h+(k-h)*(t-p)/(q-p))
        return (a[0]+ux*t-uy*v,a[1]+uy*t+ux*v)
    return [world(lo,0),world(hi,0),world(hi,1),world(lo,1)]


def door_swings(model):
    for block in model.query("INSERT"):
        for e in recursive_decompose([block]):
            if e.dxftype()!="ARC" or not 500<=e.dxf.radius<=1350:
                continue
            if abs((e.dxf.end_angle-e.dxf.start_angle)%360-90)>10:
                continue
            center=e.ocs().to_wcs(e.dxf.center)
            yield dict(handle=block.dxf.handle,hinge=list(center)[:2],
                       ends=[list(p)[:2] for p in [e.start_point,e.end_point]],radius=e.dxf.radius)


def threshold(swing, jambs, tolerance=50):
    """Choose the closed radius using two known jamb centres. Reject ambiguous arcs."""
    def distance(p,q):
        return hypot(p[0]-q[0],p[1]-q[1])
    matches=[]
    for a,b in (jambs,jambs[::-1]):
        for end in swing["ends"]:
            if distance(swing["hinge"],a)<=tolerance and distance(end,b)<=tolerance:
                matches.append((a,b))
    return matches[0] if len(matches)==1 else None
