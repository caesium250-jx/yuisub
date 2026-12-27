import math, os, tempfile
import numpy as np
from .audio import pcm,key

def peaks(samples):
    if not samples.size:return np.empty((0,2),dtype='<i2')
    if samples.size%16:samples=np.pad(samples,(0,16-samples.size%16))
    a=samples.reshape(-1,16)
    return np.stack((a.min(axis=1),a.max(axis=1)),axis=1)

class Pyramid:
    def __init__(self,path,n):
        self.levels=[];off=0
        while n:
            self.levels.append(np.memmap(path,mode='r',dtype='<i2',offset=off,shape=(n,2)))
            if n<=512:break
            off+=n*4;n=(n+3)//4
    def pixels(self,start,mspp,width):
        level=max(0,min(len(self.levels)-1,int(math.log(max(1,mspp/2),4))))
        a=self.levels[level];step=2*4**level
        result=np.zeros((width,2),dtype='<i2')
        left=np.floor((start+np.arange(width)*mspp)/step).astype('i8')
        right=np.ceil((start+(np.arange(width)+1)*mspp)/step).astype('i8')
        for x,(lo,hi) in enumerate(zip(left,right)):
            lo=max(0,lo);hi=min(len(a),max(lo+1,hi))
            if lo<len(a) and hi>lo:
                result[x,0]=a[lo:hi,0].min()
                result[x,1]=a[lo:hi,1].max()
        return result

def generate(path,track,cache,ctrl,report):
    base=key(path)+'-'+str(track)
    for f in cache.glob(base+'-*.pcm'):
        try:return Pyramid(f,int(f.stem.split('-')[-1]))
        except (OSError,ValueError):pass
    fd,tmp=tempfile.mkstemp(dir=cache);n=0
    try:
        with os.fdopen(fd,'w+b') as out:
            pending=np.empty(0,dtype='<i2')
            for samples in pcm(path,track,ctrl.cancel,ctrl):
                samples=np.concatenate((pending,samples))
                count=samples.size//16*16
                pending=samples[count:]
                data=peaks(samples[:count]);n+=len(data)
                out.write(data.tobytes());report(n*2)
            if pending.size and not ctrl.cancel.is_set():
                data=peaks(pending);n+=len(data);out.write(data.tobytes())
            if not n or ctrl.cancel.is_set():return
            length=n;offset=0
            while length>512:
                if ctrl.cancel.is_set():return
                out.seek(offset)
                block=np.frombuffer(out.read(length*4),dtype='<i2').reshape(-1,2)
                if length%4:block=np.pad(block,((0,4-length%4),(0,0)),mode='edge')
                block=block.reshape(-1,4,2)
                out.seek(0,2)
                out.write(np.stack((block[:,:,0].min(1),block[:,:,1].max(1)),axis=1).tobytes())
                offset+=length*4;length=len(block)
        dest=cache/f'{base}-{n}.pcm'
        if not dest.exists():os.replace(tmp,dest)
        return Pyramid(dest,n)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
