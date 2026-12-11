"""Continuous subpixel still motion. No integer crop windows or frame rounding."""
import cv2
import numpy as np

def zoom(scene, frame):
    t = np.clip(frame / max(1, scene['motion_n'] - 1), 0, 1)
    u = t*t*(3-2*t)
    return 1 + scene['amp'] * (u if scene['direction'] == 'push' else 1-u)

def load_source(path, width=1920, height=1080):
    im = cv2.imread(str(path))
    if im is None: raise ValueError(f'Cannot read {path}')
    # Cover fit once. Preserve floating centering and transform directly from source.
    h,w = im.shape[:2]
    return im, max(width/w,height/h), (w,h)

def frame(source, scene, index, width=1920, height=1080):
    im, fit, (w,h) = source
    z = zoom(scene,index); ox,oy=scene['origin']
    m = np.array([[fit*z,0,(width-w*fit)*z/2+width*ox*(1-z)],
                  [0,fit*z,(height-h*fit)*z/2+height*oy*(1-z)]],np.float64)
    return cv2.warpAffine(im,m,(width,height),flags=cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE)

def measure_clip(path, scene, start, count=90, source_start=None):
    """Track exported pixels; residual relative to continuous expected transform.

    Units are output pixels. Excludes subtitles. Rejects too few tracked points.
    """
    source_start = start if source_start is None else source_start
    cap=cv2.VideoCapture(str(path));cap.set(cv2.CAP_PROP_POS_FRAMES,start)
    ok,im=cap.read()
    if not ok: raise ValueError('Unreadable starting frame')
    prev=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
    mask=np.zeros_like(prev);mask[70:850,80:1840]=255
    errors=[];accelerations=[];residuals=[];tracked=[]
    for k in range(1,count):
        ok,im=cap.read()
        if not ok: raise ValueError('Clip shorter than requested')
        gray=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
        pts=cv2.goodFeaturesToTrack(prev,300,.02,18,mask=mask)
        q,status,err=cv2.calcOpticalFlowPyrLK(prev,gray,pts,None,winSize=(25,25),maxLevel=3,criteria=(cv2.TERM_CRITERIA_EPS|cv2.TERM_CRITERIA_COUNT,30,.001))
        valid=(status.ravel()==1)&(err.ravel()<15)
        p=pts[valid,0];q=q[valid,0]
        if len(p)<30: raise ValueError('Insufficient tracked texture')
        ratio=zoom(scene,source_start+k)/zoom(scene,source_start+k-1)
        center=np.array([1920*scene['origin'][0],1080*scene['origin'][1]])
        want=(p-center)*ratio+center
        delta=q-want
        med=np.median(delta,axis=0)
        residuals.append(med.tolist());errors.append(float(np.linalg.norm(med)));tracked.append(len(p))
        prev=gray
    cap.release()
    # Adjacent changes of residual measure unintended jitter, independent of planned easing.
    accel=np.linalg.norm(np.diff(np.array(residuals),axis=0),axis=1)
    return {'start_frame':start,'frames':count,'median_residual_px':float(np.median(errors)),
            'p95_residual_px':float(np.percentile(errors,95)),'p95_jitter_px':float(np.percentile(accel,95)),
            'max_jitter_px':float(max(accel)),'minimum_tracked_points':min(tracked),
            'pass':bool(np.percentile(errors,95)<.12 and np.percentile(accel,95)<.15)}
