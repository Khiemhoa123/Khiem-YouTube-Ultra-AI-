"""Local semantic ranking. The model scores scenes, not biometric identity."""
import os, json, subprocess, io, re, tempfile, math
from pathlib import Path
def model_path(kind):
 base=Path(__file__).resolve().parent
 roots=[Path(os.environ['CAPCUT_AI_MODELS'])] if os.environ.get('CAPCUT_AI_MODELS') else []
 roots += [base/'models', *sorted(base.parent.glob('*/models'),reverse=True)]
 roots += list((Path.home() / '.cache/huggingface/hub' / ('models--openai--clip-vit-base-patch32' if kind=='clip' else 'models--Systran--faster-whisper-base') / 'snapshots').glob('*'))
 for root in roots:
  for p in (root/kind,root):
   if not (p/'config.json').is_file(): continue
   if kind=='clip':
    if (p/'preprocessor_config.json').is_file() and ((p/'model.safetensors').is_file() or (p/'pytorch_model.bin').is_file()) and ((p/'tokenizer.json').is_file() or ((p/'vocab.json').is_file() and (p/'merges.txt').is_file())): return p.resolve()
   elif (p/'model.bin').is_file(): return p.resolve()
 raise FileNotFoundError(f'Thiếu model {kind} hợp lệ. Chạy CAI_AI.bat hoặc chép models từ bản cũ.')
def sample_times(kind,start,length,mode):
 # Quantize within the chosen interval, never floor a short shot into
 # an unrelated earlier scene. Reuse nearby samples to keep CLIP responsive.
 if kind=='image': return [0.0]
 start=float(start);length=float(length)
 if not math.isfinite(start) or not math.isfinite(length) or length<=0:return []
 step={"Fast":2.0,"Smart":1.0,"Deep":.5}.get(mode,1.)
 offsets=[.5] if mode=="Fast" else [.2,.5,.8]
 result=[]
 for offset in offsets:
  at=start+length*offset
  snapped=round(at/step)*step
  chosen=snapped if start<snapped<start+length else at
  # Keep millisecond rounding within the candidate window.
  result.append(min(start+length-1e-7,max(start,round(chosen,3))))
 return list(dict.fromkeys(result))

class Semantic:
 def __init__(self,log,mode="Smart"):
  import torch
  from transformers import CLIPModel, CLIPProcessor
  from PIL import Image
  self.torch=torch; self.Image=Image; self.log=log; self.cache={}; self.texts={}
  self.mode=mode; self.db=__import__("sqlite3").connect(str(Path(__file__).parent/"ai_cache.sqlite")); self.db.execute("CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, v BLOB)"); self.device='cuda' if torch.cuda.is_available() else 'cpu'
  root=model_path('clip'); log('CLIP model: '+str(root))
  self.model=CLIPModel.from_pretrained(str(root),local_files_only=True).eval()
  try: self.model=self.model.to(self.device)
  except RuntimeError as e:
   log('CUDA lỗi; dùng CPU: '+str(e)); self.device='cpu'; self.model=self.model.to('cpu')
  self.processor=CLIPProcessor.from_pretrained(str(root),local_files_only=True)
  if self.device=='cuda':
   # CUDA can accept model.to() but fail on the first actual kernel.
   # Test a real inference before starting thousands of scene rankings.
   try:
    with torch.inference_mode():
     test=self.processor(text=['test'],return_tensors='pt',padding=True).to('cuda')
     self._embedding(self.model.get_text_features(**test))
     torch.cuda.synchronize()
   except Exception as exc:
    log('CLIP CUDA khong tuong thich GPU; tu dong chuyen CPU: '+str(exc))
    self._cpu_fallback()
  log('CLIP local: '+self.device)
 def _embedding(self, output):
  # Transformers versions return either a tensor or projected pooled output.
  v=output if self.torch.is_tensor(output) else getattr(output,'pooler_output',None)
  if not self.torch.is_tensor(v):
   raise TypeError('CLIP did not return a projected embedding tensor')
  return v/v.norm(dim=-1,keepdim=True).clamp_min(1e-12)
 def _cpu_fallback(self):
  if self.device=='cpu': return
  self.device='cpu'
  self.model=self.model.to('cpu')
  self.texts.clear()
  self.cache.clear()
  self.log('CLIP: da chuyen CPU, tiep tuc cham diem AI.')
 def feature(self,kind,path,start):
  start=float(start) if kind=="video" else 0; st=Path(path).stat(); key=(str(path),kind,start,st.st_size,st.st_mtime_ns,"clip-base-v2-in-window"); disk=json.dumps(key)
  hit=self.db.execute("SELECT v FROM cache WHERE k=?",(disk,)).fetchone()
  if hit: return self.torch.tensor(__import__("numpy").frombuffer(hit[0],dtype="float32").copy()).reshape(1,-1)
  if key in self.cache:return self.cache[key]
  try:
   if kind=='image':
    from PIL import ImageOps
    with self.Image.open(path) as original: im=ImageOps.exif_transpose(original).convert('RGB')
   else:
    errors=[];im=None
    for codec in ('png','mjpeg'):
     args=['ffmpeg','-hide_banner','-nostdin','-v','error','-ss',str(start),'-i',str(path),
           '-map','0:v:0','-an','-sn','-dn','-frames:v','1','-filter_threads','1',
           '-vf','scale=320:-2','-threads:v','1','-c:v',codec,'-f','image2pipe','pipe:1']
     try:
      result=subprocess.run(args,capture_output=True,timeout=25,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
      if result.returncode or not result.stdout: raise ValueError(result.stderr.decode(errors='replace')[-250:] or 'empty frame')
      with self.Image.open(io.BytesIO(result.stdout)) as decoded: im=decoded.convert('RGB')
      break
     except (ValueError,OSError,subprocess.SubprocessError) as exc: errors.append(f'{codec}: {exc}')
    if im is None: raise ValueError(' | '.join(errors))
  except Exception as e:
   self.log('CLIP GIẢI MÃ: không đọc được mẫu '+str(path)+f' @ {start:.3f}s: '+str(e)); self.cache[key]=None; return None
  try:
   try:
    with self.torch.inference_mode():
     v=self._embedding(self.model.get_image_features(**self.processor(images=im,return_tensors='pt').to(self.device)))
   except RuntimeError:
    if self.device!='cuda': raise
    self._cpu_fallback()
    with self.torch.inference_mode():
     v=self._embedding(self.model.get_image_features(**self.processor(images=im,return_tensors='pt').to(self.device)))
   self.cache[key]=v.cpu().float(); self.db.execute("INSERT OR REPLACE INTO cache VALUES (?,?)",(disk,self.cache[key].numpy().tobytes())); self.db.commit(); return self.cache[key]
  except Exception as e:
   self.log('CLIP SUY LUẬN: đã đọc hình nhưng chấm điểm lỗi '+str(path)+f' @ {start:.3f}s: '+str(e)); self.cache[key]=None; return None
 def score(self,kind,path,start,length,query):
  query=query.strip() or 'archival documentary footage'
  if query not in self.texts:
   try:
    with self.torch.inference_mode():
     v=self.model.get_text_features(**self.processor(text=[query],return_tensors='pt',padding=True,truncation=True,max_length=77).to(self.device))
     if self.device=='cuda': self.torch.cuda.synchronize()
     self.texts[query]=self._embedding(v).cpu()
   except RuntimeError as exc:
    if self.device!='cuda': raise
    self.log('CLIP CUDA loi luc cham diem, thu CPU: '+str(exc))
    self._cpu_fallback()
    with self.torch.inference_mode():
     v=self.model.get_text_features(**self.processor(text=[query],return_tensors='pt',padding=True,truncation=True,max_length=77).to('cpu'))
     self.texts[query]=self._embedding(v).cpu()
  values=[]
  for at in sample_times(kind,start,length,self.mode):
   v=self.feature(kind,path,at)
   if v is not None:values.append(float((v*self.texts[query]).sum()))
  return sum(values)/len(values) if values else -1
 def transcribe(self,path,script=''):
  # Infer English or German from common script function words; otherwise auto-detect.
  tokens=re.findall(r'[^\W\d_]+',script.lower())
  en=sum(w in {'the','and','of','to','was','were','with','that','his','her','you','have','they','from'} for w in tokens)
  de=sum(w in {'der','die','das','und','ist','war','mit','ich','nicht','den','dem','ein','eine','von','auf','sich','zu'} for w in tokens)
  language='en' if en>=3 and en>2*de else 'de' if de>=3 and de>2*en else None
  self.log('Whisper language: '+(language or 'auto'))
  # Cache complete word-level transcripts; unchanged audio skips Whisper.
  p=Path(path).resolve()
  st=p.stat()
  key=json.dumps(['whisper-base-words-v2',language,str(p),st.st_size,st.st_mtime_ns])
  self.db.execute('CREATE TABLE IF NOT EXISTS transcripts (k TEXT PRIMARY KEY, v TEXT NOT NULL)')
  hit=self.db.execute('SELECT v FROM transcripts WHERE k=?',(key,)).fetchone()
  if hit:
   try:
    return [tuple(item) for item in json.loads(hit[0])]
   except (ValueError,TypeError):
    pass
  from faster_whisper import WhisperModel
  if not hasattr(self,'whisper'):
   self.whisper=WhisperModel(str(model_path('whisper')),device='cpu',compute_type='int8',local_files_only=True)
  import numpy as np
  raw=subprocess.check_output(['ffmpeg','-v','error','-i',str(p),'-vn','-ac','1','-ar','16000','-f','f32le','-'])
  audio=np.frombuffer(raw,dtype='<f4').copy()
  seg,_=self.whisper.transcribe(audio,beam_size=1,word_timestamps=True,language=language)
  result=[(w.start,w.end,w.word) for s in seg for w in (s.words or [])]
  self.db.execute('INSERT OR REPLACE INTO transcripts(k,v) VALUES (?,?)',(key,json.dumps(result)))
  self.db.commit()
  return result

# KHIEM_V71_SMART_RANKING
from smart_v71 import install_smart_ranking
install_smart_ranking(Semantic)
