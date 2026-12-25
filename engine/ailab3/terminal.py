"""Interactive POSIX terminals, only routable from the human interface."""
import base64
import collections
import fcntl
import os
import pty
import shutil
import signal
import struct
import subprocess
import sys
import termios
import threading
import time
from pathlib import Path

def shell_child():
    fcntl.ioctl(0,termios.TIOCSCTTY,0)
    sh=os.environ.get("SHELL","")
    if not os.path.isabs(sh) or not os.access(sh,os.X_OK):
        sh="/bin/zsh" if sys.platform=="darwin" else "/bin/bash"
    os.execv(sh,[sh,"-i"])

def resize(fd,cols=80,rows=25):
    fcntl.ioctl(fd,termios.TIOCSWINSZ,struct.pack("HHHH",max(2,min(160,int(rows))),max(10,min(400,int(cols))),0,0))

def b64(data):
    return base64.b64encode(data).decode("ascii")

class Terms:
    def __init__(self,publish):
        self.sessions={}
        self.lock=threading.RLock()
        self.publish=publish

    def open(self,tid,cwd,cols,rows):
        with self.lock:
            if tid not in self.sessions:
                if len(self.sessions)>=6:
                    raise ValueError("已有 6 个活动终端，请先退出不用的会话。")
                master,slave=pty.openpty()
                args=[sys.executable]
                if not getattr(sys,"frozen",False):
                    args.append(str(Path(__file__).parents[1]/"entry.py"))
                args.append("--terminal-child")
                env={k:v for k,v in os.environ.items() if not k.startswith(("_PYI_","AILAB3_")) and
                     k not in ("DEEPSEEK_API_KEY","GEMINI_API_KEY","OPENAI_API_KEY","ANTHROPIC_API_KEY",
                               "PYTHONPATH","PYTHONHOME","DYLD_LIBRARY_PATH","LD_LIBRARY_PATH")}
                env.update({"TERM":"xterm-256color","COLORTERM":"truecolor","HISTFILE":"/dev/null","PYINSTALLER_RESET_ENVIRONMENT":"1"})
                try:
                    resize(slave,cols,rows)
                    p=subprocess.Popen(args,stdin=slave,stdout=slave,stderr=slave,cwd=cwd,
                                       close_fds=True,start_new_session=True,env=env)
                except Exception:
                    os.close(master)
                    raise
                finally:
                    os.close(slave)
                entry=self.sessions[tid]={"fd":master,"p":p,"seq":0,"tail":bytearray()}
                threading.Thread(target=self.read,args=(tid,entry),daemon=True).start()
            e=self.sessions[tid]
            resize(e["fd"],cols,rows)
            return {"seq":e["seq"],"data":b64(e["tail"]),"pid":e["p"].pid}

    def read(self,tid,e):
        fd=e["fd"]
        try:
            while chunk:=os.read(fd,8192):
                with self.lock:
                    e["seq"]+=1
                    e["tail"].extend(chunk)
                    if len(e["tail"])>65536:
                        del e["tail"][:-65536]
                    seq=e["seq"]
                self.publish("pty",{"topic":tid,"seq":seq,"pid":e["p"].pid,"data":b64(chunk)})
        except OSError:
            pass
        finally:
            with self.lock:
                if self.sessions.get(tid) is e:
                    self.sessions.pop(tid)
                os.close(fd)
            try:
                e["p"].wait(2)
            except subprocess.TimeoutExpired:
                e["p"].terminate()
            self.publish("pty-exit",{"topic":tid,"pid":e["p"].pid})

    def feed(self,tid,data=None,cols=None,rows=None):
        with self.lock:
            e=self.sessions.get(tid)
            if not e:
                raise ValueError("此终端已退出。")
            if data is None:
                resize(e["fd"],cols,rows)
            else:
                raw=data.encode()
                if len(raw)>65536:
                    raise ValueError("本次粘贴超过 64 KB。")
                while raw:
                    raw=raw[os.write(e["fd"],raw):]
    def stop(self,tid):
        with self.lock:
            e=self.sessions.get(tid)
            if e and e["p"].poll() is None:
                try:
                    group=os.tcgetpgrp(e["fd"])
                    if group>1 and group!=os.getpgrp():
                        os.killpg(group,signal.SIGHUP)
                    os.killpg(e["p"].pid,signal.SIGHUP)
                except OSError:
                    pass
    def close(self):
        for tid in list(self.sessions):
            self.stop(tid)

