"""Account cookies are opt-in, validated and never returned by the API."""
import os,subprocess,tempfile,threading,time
from pathlib import Path

AGE_MARKERS=('sign in to confirm your age','confirm your age','age-restricted','age restricted','inappropriate for some users')
def needs_auth(message):
    import re,unicodedata
    msg=unicodedata.normalize('NFKC',message).lower().replace('’',"'").replace('`',"'")
    msg=re.sub(r"\byou[' ]re\b",'you are',msg)
    msg=re.sub(r'\s+',' ',msg)
    return any(x in msg for x in AGE_MARKERS) or ('not a bot' in msg and ('sign in' in msg or 'confirm' in msg))

def valid_format(data):
    if not 0<len(data)<=1024*1024 or b'\x00' in data:return False
    try:text=data.decode('utf-8-sig')
    except UnicodeDecodeError:return False
    lines=[line for line in text.splitlines() if line and not line.startswith('#') or line.startswith('#HttpOnly_')]
    return bool(lines) and all(len(line.split('\t'))==7 for line in lines)

class CookieManager:
    def __init__(self,path=None,runner=None,start=True):
        self.path=Path(path or os.environ.get('PQMS_YOUTUBE_COOKIES','/etc/partyqueue-youtube-cookies.txt'))
        self.runner=runner or subprocess.run
        self.lock=threading.Lock()
        self.result={'state':'UNKNOWN','checked_at':None,'message':'Noch nicht geprüft'}
        if start:threading.Thread(target=self._loop,daemon=True).start()
    def status(self):
        with self.lock:return dict(self.result)
    def check(self):
        with self.lock:
            if not self.path.is_file():
                self.result={'state':'MISSING','checked_at':time.time(),'message':'Cookie-Datei fehlt'}
                return dict(self.result)
            try:
                proc=self.runner(['yt-dlp','--no-config','--cookies',str(self.path),'--simulate','--no-playlist','https://www.youtube.com/watch?v=_EVKy35L7MM'],capture_output=True,text=True,timeout=90,check=False)
                output=((proc.stderr or '')+'\n'+(proc.stdout or '')).lower()
                if 'cookies are no longer valid' in output or 'cookies have been rotated' in output:
                    state,message='INVALID','YouTube-Anmeldecookies sind ungültig oder rotiert'
                elif proc.returncode!=0 and needs_auth(output):state,message='INVALID','Altersbestätigung fehlgeschlagen'
                elif proc.returncode==0:state,message='VALID','Altersbeschränktes Referenzvideo erreichbar'
                else:state,message='UNKNOWN','Prüfung fehlgeschlagen; möglicherweise Netzwerk- oder YouTube-Problem'
            except Exception:state,message='UNKNOWN','Prüfung technisch fehlgeschlagen'
            self.result={'state':state,'checked_at':time.time(),'message':message}
            return dict(self.result)
    def upload(self,data):
        if not valid_format(data):raise ValueError('Ungültige Netscape-cookies.txt (maximal 1 MiB)')
        parent=self.path.parent
        if not parent.is_dir():raise ValueError('Cookie-Zielverzeichnis existiert nicht')
        with self.lock:
            fd,name=tempfile.mkstemp(prefix='.pqms-cookies-',dir=parent)
            try:
                os.fchmod(fd,0o600)
                with os.fdopen(fd,'wb') as out:out.write(data)
                # Syntax check before replacing the active file. Authentication is checked afterwards.
                # Verify uploaded credentials against the reference before replacing active cookies.
                proc=self.runner(['yt-dlp','--no-config','--cookies',name,'--simulate','--no-playlist','https://www.youtube.com/watch?v=_EVKy35L7MM'],capture_output=True,text=True,timeout=90,check=False)
                output=((proc.stderr or '')+'\n'+(proc.stdout or '')).lower()
                if proc.returncode or 'cookies are no longer valid' in output or 'cookies have been rotated' in output:
                    raise ValueError('Neue Cookies konnten nicht authentifiziert werden; bisherige Datei bleibt erhalten')
                os.replace(name,self.path)
            finally:
                if os.path.exists(name):os.unlink(name)
        return self.check()
    def _loop(self):
        while True:
            self.check()
            time.sleep(86400)
