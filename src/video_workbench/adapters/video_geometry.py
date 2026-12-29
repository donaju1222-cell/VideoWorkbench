"""Pure C1 display geometry, shared by playback and static frames."""
from fractions import Fraction

def display_geometry(stream):
    """FFprobe display matrix rotation is counterclockwise; lavfi transpose is explicit.

    Returns display width/height and a per-input rotation, without touching source data.
    """
    import math
    matrix=next((x.get('displaymatrix') for x in stream.get('side_data_list',[]) if x.get('displaymatrix')),None)
    if matrix:
        values=[int(v) for line in matrix.strip().splitlines() for v in line.split(':',1)[1].split()]
        if len(values)>=5 and values[0]*values[4]-values[1]*values[3]<0:raise ValueError('当前比较未验证镜像显示矩阵')
    rotation=next((x['rotation'] for x in stream.get('side_data_list',[]) if 'rotation' in x),stream.get('tags',{}).get('rotate',0))
    clockwise=(-float(rotation))%360
    nearest=round(clockwise/90)*90%360
    if min(abs(clockwise-nearest),360-abs(clockwise-nearest))>.1:raise ValueError('当前比较未验证非直角旋转矩阵')
    try:sar=float(Fraction(stream.get('sample_aspect_ratio','1:1').replace(':','/')))
    except (ValueError,ZeroDivisionError):sar=1
    if not math.isfinite(sar) or sar<=0:sar=1
    width=float(stream['width'])*sar;height=float(stream['height'])
    if nearest in (90,270):width,height=height,width
    return width,height,{0:'',90:'transpose=clock,',180:'hflip,vflip,',270:'transpose=cclock,'}[nearest]

def comparison_graph(left,right):
    width,height,_=display_geometry(left);w=max(2,round(width/2)*2);h=max(2,round(height/2)*2)
    chains=[]
    for n,stream in enumerate((left,right),1):
        dw,dh,rotation=display_geometry(stream);factor=min(w/dw,h/dh)
        fitw=min(w,max(2,round(dw*factor/2)*2));fith=min(h,max(2,round(dh*factor/2)*2))
        chains.append(f'[vid{n}]'+rotation+f'scale={fitw}:{fith},setsar=1,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2[v{n}]')
    return ';'.join(chains)+';[v1][v2]hstack=shortest=1[vo]'
