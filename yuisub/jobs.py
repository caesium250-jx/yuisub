import traceback
from PySide6.QtCore import QObject, Signal, QRunnable, QThreadPool, Slot, Qt

class Bridge(QObject):
    done=Signal(object,object,object)
    @Slot(object,object,object)
    def deliver(self,ok,fail,result):
        if fail:fail(result)
        else:ok(result)

class Job(QRunnable):
    def __init__(self,fn,ok,fail):
        super().__init__();self.fn=fn;self.ok=ok;self.fail=fail
    def run(self):
        try:result=self.fn()
        except Exception as e:
            traceback.print_exc();bridge.done.emit(None,self.fail,str(e))
        else:bridge.done.emit(self.ok,None,result)
bridge=Bridge()
bridge.done.connect(bridge.deliver,Qt.QueuedConnection)
def run(fn,ok,fail):
    QThreadPool.globalInstance().start(Job(fn,ok,fail))
