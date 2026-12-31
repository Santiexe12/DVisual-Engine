"""Exercise the real supervisor against controlled, genuine subprocesses, no TTS."""
import os,sys,subprocess,tempfile,threading,time,unittest
from pathlib import Path
from unittest.mock import patch
from voice_core.backend import service
from voice_core.backend.protocol import VoiceError

FAKE=r"""
import sys,json,time
mode=sys.argv[1]
if mode=='blocked_pipe':
    time.sleep(30)
    raise SystemExit
for line in sys.stdin:
    d=json.loads(line);r=d['request_id']
    def send(event,**kw):
        print(json.dumps(dict(request_id=r,event=event,**kw)),flush=True)
    if d['op']=='cancel':continue
    if mode=='dead':raise SystemExit(7)
    if mode=='no_phase':time.sleep(30)
    send('phase',phase='TORCH',message='PyTorch test')
    if mode=='hung':time.sleep(30)
    if mode=='duplicate':
        while True:
            time.sleep(.03);send('phase',phase='TORCH',message='Repeated')
    if mode in ('running_hang','running_duplicate','progress'):
        send('phase',phase='RUNNING',message='Synthesis test')
        for i in range(12 if mode=='progress' else 100):
            time.sleep(.04)
            if mode!='running_hang':send('chunk',frames=i+1 if mode=='progress' else 1,seconds=i*.01)
        if mode!='progress':time.sleep(30)
    send('finished',runtime_seconds=0,pocket='test',torch='test')
"""

class Watchdog(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        p=patch.dict(os.environ,LOCALAPPDATA=self.temp.name);p.start();self.addCleanup(p.stop)
        self.service=service.VoiceService(sys.executable,self.temp.name)
        self.addCleanup(self.service.close)
        p=patch.multiple(service,STARTUP_TIMEOUT=.25,COLD_RUNTIME_TIMEOUT=.25,LOAD_PHASE_TIMEOUT=.25,INFERENCE_IDLE_TIMEOUT=.25,CANCEL_GRACE=.15)
        p.start();self.addCleanup(p.stop)
    def process(self,mode):
        real=subprocess.Popen
        def launch(cmd,**kwargs):
            return real([sys.executable,'-u','-c',FAKE,mode],**kwargs)
        return patch.object(service.subprocess,'Popen',side_effect=launch)
    def fail(self,mode,code,op='capabilities',**kwargs):
        start=time.monotonic()
        with self.process(mode),self.assertRaises(VoiceError) as cm:
            self.service.request(op,timeout=2,**kwargs)
        self.assertEqual(cm.exception.code,code)
        self.assertLess(time.monotonic()-start,1.6)
        self.assertIsNone(self.service.proc)
        self.assertFalse(list(self.service.output.glob('*.part')))
    def test_cold_import_deadline_recovery_and_reuse(self):
        self.fail('hung','MODEL_LOAD_TIMEOUT')
        self.assertTrue(self.service.log.is_file())
        with self.process('success'):
            self.service.request('capabilities')
            pid=self.service.proc.pid
            self.service.request('capabilities')
            self.assertEqual(self.service.proc.pid,pid)
        self.assertTrue(self.service.log.with_name('worker-startup.previous.log').is_file())
    def test_no_phase(self):
        self.fail('no_phase','MODEL_LOAD_TIMEOUT')
    def test_dead_worker(self):
        self.fail('dead','IO_ERROR')
    def test_repeated_phase_does_not_extend_deadline(self):
        self.fail('duplicate','MODEL_LOAD_TIMEOUT')
    def test_inference_stall(self):
        self.fail('running_hang','GENERATION_TIMEOUT')
    def test_duplicate_frames_are_not_progress(self):
        self.fail('running_duplicate','GENERATION_TIMEOUT')
    def test_progress_extends_idle_deadline(self):
        ev=[]
        with self.process('progress'):
            self.service.request('capabilities',timeout=2,event=ev.append)
        self.assertEqual(sum(e.get('event')=='chunk' for e in ev),12)
        self.assertIsNotNone(self.service.proc)
    def test_cancel_during_import(self):
        stop=threading.Event()
        def observe(e):
            if e.get('phase')=='TORCH':stop.set()
        self.fail('hung','CANCELLED',stop=stop,event=observe)
    def test_cancel_during_running(self):
        stop=threading.Event()
        def observe(e):
            if e.get('phase')=='RUNNING':stop.set()
        self.fail('running_hang','CANCELLED',stop=stop,event=observe)
    def test_blocked_stdin_cannot_block_supervisor(self):
        # Pipe payload exceeds a typical OS pipe buffer; the child never reads it.
        self.fail('blocked_pipe','MODEL_LOAD_TIMEOUT','generate',text='x'*100000)
    def test_cancel_previously_ready_does_not_kill(self):
        with self.process('success'):
            self.service.request('capabilities')
            pid=self.service.proc.pid
            stop=threading.Event();stop.set()
            with self.assertRaises(VoiceError) as cm:self.service.request('capabilities',stop=stop)
            self.assertEqual(cm.exception.code,'CANCELLED')
            self.assertEqual(self.service.proc.pid,pid)
    def test_import_cancellation_preserves_previous_sample(self):
        old=self.service.output/'previous.wav';old.write_bytes(b'previous')
        stop=threading.Event()
        self.fail('hung','CANCELLED',stop=stop,event=lambda e:stop.set() if e.get('phase')=='TORCH' else None)
        self.assertEqual(old.read_bytes(),b'previous')

if __name__=='__main__':unittest.main()
