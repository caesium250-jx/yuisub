from time import monotonic

class History:
    def __init__(self):
        self.undo=[];self.redo=[];self.last=None;self.when=0;self.serial=0
    def push(self,state,key=None):
        now=monotonic()
        if key is None or self.last!=key or now-self.when>0.8 or self.redo:
            self.undo.append(state)
            limit=max(8,min(200,2000000//max(1,len(state[0]))))
            del self.undo[:-limit]
        self.redo.clear();self.when=now;self.last=key;self.serial+=1
    def take(self,state,redo=False):
        a,b=(self.redo,self.undo) if redo else (self.undo,self.redo)
        if a:
            b.append(state);self.last=None;self.serial+=1
            return a.pop()
