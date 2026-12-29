"""Normalized paired-image geometry; all lengths are viewport DIPs, not source pixels."""
from dataclasses import dataclass
import math

MIN_ZOOM=1.
MAX_ZOOM=16.
@dataclass(frozen=True)
class ViewState:
    u:float=.5
    v:float=.5
    z:float=1.

def fit_regions(viewports,displays):
    spans=[]
    for (w,h),(dw,dh) in zip(viewports,displays):
        if min(w,h,dw,dh)<=0:raise ValueError('无效视口或显示几何')
        scale=min(w/dw,h/dh);spans.append((w/(dw*scale),h/(dh*scale)))
    base=(max(1.,min(p[0] for p in spans)),max(1.,min(p[1] for p in spans)))
    regions=[]
    for (w,h),(dw,dh) in zip(viewports,displays):
        ratio=dw/dh;unit=min(w/(ratio*base[0]),h/base[1]);rw=ratio*base[0]*unit;rh=base[1]*unit
        regions.append(((w-rw)/2,(h-rh)/2,rw,rh))
    return base,regions

def bounded(state,base):
    if not all(math.isfinite(v) for v in (state.u,state.v,state.z)):raise ValueError('无效视野状态')
    z=max(MIN_ZOOM,min(MAX_ZOOM,state.z))
    # Shared controlled padding keeps cursor anchoring continuous across the fit-width threshold.
    # At most half the effective viewport may be blank; at 1x always return to centered fit.
    if z<=MIN_ZOOM+1e-12:return ViewState(.5,.5,MIN_ZOOM)
    return ViewState(max(0.,min(1.,state.u)),max(0.,min(1.,state.v)),z)

def anchored(state,base,region,point,content,new_zoom):
    z=max(MIN_ZOOM,min(MAX_ZOOM,new_zoom));x,y,w,h=region
    return bounded(ViewState(content[0]-(point[0]-x-w/2)/w*base[0]/z,content[1]-(point[1]-y-h/2)/h*base[1]/z,z),base)

def panned(state,base,region,delta):
    return bounded(ViewState(state.u-delta[0]/region[2]*base[0]/state.z,state.v-delta[1]/region[3]*base[1]/state.z,state.z),base)

def image_rect(state,base,region):
    x,y,w,h=region;rw=w*state.z/base[0];rh=h*state.z/base[1]
    return x+w/2-state.u*rw,y+h/2-state.v*rh,rw,rh
