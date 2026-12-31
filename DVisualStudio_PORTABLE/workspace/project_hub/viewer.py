# SPDX-License-Identifier: GPL-3.0-or-later
from qtui.binding import W,G,C,Qt
from ..amateur import tr2 as t
from pathlib import Path
import shutil,tempfile,subprocess,os

def snapshot(widget):
    name,_=W.QFileDialog.getSaveFileName(widget,t('Guardar captura','Save screenshot'),'DVisual.png','PNG (*.png)')
    if not name:return
    f=C.QFile(name)
    if not f.open(C.QIODevice.WriteOnly|C.QIODevice.NewOnly) or not widget.grab().save(f,'PNG'):
        W.QMessageBox.warning(widget,'DVisual',t('Elige un archivo nuevo.','Choose a new file.'))
    f.close()

class Recorder(C.QObject):
    def __init__(self,widget):
        super().__init__(widget)
        self.widget=widget;widget.installEventFilter(self)
        self.timer=C.QTimer(self);self.timer.timeout.connect(self.take)
        self.proc=C.QProcess(self);self.proc.finished.connect(self.finished)
        self.tmp=None
        widget.destroyed.connect(self.abort)
    def abort(self,*args):
        self.timer.stop()
        self.proc.blockSignals(True)
        if self.proc.state()!=C.QProcess.NotRunning:
            self.proc.kill();self.proc.waitForFinished(1500)
        if self.tmp:self.tmp.cleanup();self.tmp=None
    def eventFilter(self,obj,event):
        if event.type()==C.QEvent.Close and self.tmp:
            if self.timer.isActive():self.finish()
            event.ignore()
            return True
        return False
    def toggle(self):
        if self.timer.isActive():self.finish();return
        if self.tmp:return
        exe=shutil.which('ffmpeg')
        if not exe:
            W.QMessageBox.information(self.widget,'FFmpeg',t('Instala FFmpeg para grabar MP4.','Install FFmpeg to record MP4.'));return
        path,_=W.QFileDialog.getSaveFileName(self.widget,'MP4','DVisual.mp4','MP4 (*.mp4)')
        if not path:return
        self.dest=Path(path)
        if self.dest.exists():
            W.QMessageBox.warning(self.widget,'MP4',t('Elige un nombre nuevo.','Choose a new filename.'));return
        try:self.tmp=tempfile.TemporaryDirectory(dir=self.dest.parent)
        except OSError as exc:
            W.QMessageBox.warning(self.widget,'MP4',str(exc));return
        self.output=Path(self.tmp.name)/'clip.mp4'
        self.proc.start(exe,['-nostdin','-loglevel','error','-f','image2pipe','-framerate','10','-vcodec','mjpeg','-i','pipe:0','-vf','scale=trunc(iw/2)*2:trunc(ih/2)*2','-an','-c:v','mpeg4','-threads','1','-q:v','4','-pix_fmt','yuv420p',str(self.output)])
        if not self.proc.waitForStarted(3000):
            self.abort();self.proc.blockSignals(False);W.QMessageBox.warning(self.widget,'FFmpeg',self.proc.errorString());return
        self.frame=0;self.size=self.widget.size().scaled(1280,720,Qt.KeepAspectRatio)
        self.original=self.widget.windowTitle()
        self.widget.setWindowTitle('● REC · F9 · '+self.original)
        self.timer.start(100)
    def take(self):
        if self.proc.bytesToWrite()>2000000:return
        buf=C.QBuffer();buf.open(C.QIODevice.WriteOnly)
        shot=self.widget.grab().scaled(self.size,Qt.IgnoreAspectRatio,Qt.SmoothTransformation)
        if not shot.save(buf,'JPEG',87):self.finish();return
        self.proc.write(buf.data());self.frame+=1
        if self.frame>=600:self.finish()
    def finish(self):
        self.timer.stop();self.proc.closeWriteChannel()
        self.widget.setWindowTitle(self.original)
    def finished(self,code,*args):
        if not self.tmp:return
        self.timer.stop()
        try:
            self.widget.setWindowTitle(self.original)
            if code:raise ValueError(bytes(self.proc.readAllStandardError()).decode(errors='replace')[:400])
            from .publication import _no_replace
            _no_replace(self.output,self.dest)
        except Exception as exc:W.QMessageBox.warning(self.widget,'MP4',str(exc))
        finally:self.tmp.cleanup();self.tmp=None

def capture(widget):
    if hasattr(widget,'dv_rec'):return
    widget.dv_rec=Recorder(widget)
    for key,fn in [('F8',lambda:snapshot(widget)),('F9',widget.dv_rec.toggle)]:
        shortcut=(G.QShortcut if hasattr(G,"QShortcut") else W.QShortcut)(G.QKeySequence(key),widget)
        shortcut.activated.connect(fn)

class Compare(W.QWidget):
    def __init__(self,owner,models):
        from visual_core.camera import Camera
        import numpy as np
        super().__init__(owner,Qt.Window)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.models=models;self.cameras=[]
        for name,count,mesh,size in models:
            cam=Camera();v=mesh.reshape(-1,3)
            cam.fit((v.min(0),v.max(0)),aspect=.8);self.cameras.append(cam)
        self.setWindowTitle(t('Arrastra para girar · Rueda para acercar · F8 PNG · F9 MP4','Drag to orbit · Scroll to zoom · F8 PNG · F9 MP4'))
        self.resize(960,550);self.setMinimumSize(500,340);capture(self)
    def mousePressEvent(self,e):self.start=e.pos()
    def mouseMoveEvent(self,e):
        if not hasattr(self,'start'):return
        diff=e.pos()-self.start;self.start=e.pos()
        for cam in self.cameras:cam.orbit(diff.x(),diff.y())
        self.update()
    def wheelEvent(self,e):
        for cam in self.cameras:cam.zoom(e.angleDelta().y()/120)
        self.update()
    def paintEvent(self,event):
        import numpy as np
        p=G.QPainter(self)
        try:
            w=self.width()//len(self.models);h=self.height()-70
            for n,(name,count,mesh,size) in enumerate(self.models):
                p.fillRect(n*w,0,w,self.height(),G.QColor('#111f32' if not n else '#132b34'))
                p.setPen(G.QColor('#eff5ff'));p.drawText(n*w+16,25,name[:46])
                p.drawText(n*w+16,48,f'{count:,} △   ·   {size/1048576:.3f} MiB   ·   {len(mesh):,} '+t('visibles','shown'))
                points,ok=self.cameras[n].project(mesh,w,h)
                tris=points.reshape(-1,3,3)
                visible=ok.reshape(-1,3).all(1)
                p.setPen(G.QPen(G.QColor('#16283c'),0.4))
                normals=np.cross(mesh[:,1]-mesh[:,0],mesh[:,2]-mesh[:,0])
                shading=70+125*np.abs(normals@np.array([.36,.8,.47]))/(np.linalg.norm(normals,axis=1)+1e-10)
                for k in tris[:,:,2].mean(1).argsort()[::-1]:
                    if not visible[k]:continue
                    tri=tris[k]
                    shade=int(shading[k])
                    p.setBrush(G.QColor(shade//2,shade,230 if not n else 175))
                    p.drawPolygon(G.QPolygonF([C.QPointF(n*w+x,62+y) for x,y,z in tri]))
        finally:p.end()
