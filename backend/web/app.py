from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import uuid, json
from pathlib import Path
from fastapi import APIRouter, FastAPI, UploadFile, File, Form, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
from backend.task_service import TaskQueueFull, TaskService, TaskServiceUnavailable, task_options
from backend.workflow.importer import WorkflowImporter
from backend.video.pipeline import VideoPipeline
from database.db import connect, init_db
from database.task_store import TaskConflict, TaskStore
ROOT=Path(__file__).resolve().parents[2]
router=APIRouter()
INDEX='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>AI短剧工作流</title>
<style>
body{font-family:Arial;max-width:980px;margin:40px auto;padding:0 20px;background:#f5f7fb;color:#182230}
main{background:#fff;padding:28px;border-radius:14px;box-shadow:0 4px 20px #ccd}
section{border-top:1px solid #e5e7eb;margin-top:24px;padding-top:16px}
button{padding:10px 18px;background:#2563eb;color:#fff;border:0;border-radius:8px;cursor:pointer}
button:disabled{background:#94a3b8;cursor:not-allowed}
input,select{padding:9px;margin:6px}
pre{background:#101827;color:#d1e8ff;padding:16px;border-radius:8px;overflow:auto;max-height:420px}
.bar{background:#e2e8f0;border-radius:999px;height:14px;overflow:hidden;margin:14px 0 6px}
.bar>div{height:100%;width:0;background:linear-gradient(90deg,#2563eb,#06b6d4);transition:width .4s ease}
.pct{font-weight:700;color:#2563eb}
.st{color:#475569;min-height:1.2em}
</style><main>
<h1>AI Novel Studio · Workflow Core</h1>
<p>TXT → 章节 → 摘要 → 人物/事件/伏笔 → Story Bible → 分集 JSON → 视频</p>
<section><h2>① 小说建档</h2>
<form id=f><input type=file name=file accept=".txt" required><input name=book_name placeholder="书名（可选）"><input name=episodes type=number value=1 min=1 max=100><button id=btn>开始建档</button></form>
<div id=pg style="display:none"><div class=bar><div id=bar></div></div><div><span class=pct id=pct>0%</span> <span class=st id=st></span></div></div>
<pre id=out>等待导入…</pre></section>
<section><h2>② 视频生产</h2>
<p><select id=eps></select><button id=vbtn>生产视频</button></p>
<div id=vpg style="display:none"><div class=bar><div id=vbar></div></div><div><span class=pct id=vpct>0%</span> <span class=st id=vst></span></div></div>
<pre id=vout>正在加载分集列表…</pre></section>
<script>
let timer=null,curPct=0,vtimer=null,vcurPct=0;
f.onsubmit=async e=>{
  e.preventDefault();
  if(timer){clearInterval(timer);timer=null}
  btn.disabled=true;out.textContent='';pg.style.display='block';setProgress(0,'正在上传文件…');
  let r=await fetch('/api/import',{method:'POST',body:new FormData(f)});
  if(!r.ok){let j=await r.json().catch(()=>({}));out.textContent='错误：'+(j.error||r.status);btn.disabled=false;return}
  let {task_id}=await r.json();
  timer=setInterval(()=>poll(task_id),700);poll(task_id);
};
async function poll(id){
  try{
    let r=await fetch('/api/task/'+id);let s=await r.json();
    setProgress(s.progress||0,s.message||'');
    if(s.status==='done'){clearInterval(timer);timer=null;btn.disabled=false;setProgress(100,'完成');out.textContent=JSON.stringify(s.result,null,2)}
    else if(s.status==='error'){clearInterval(timer);timer=null;btn.disabled=false;setProgress(curPct,'出错');out.textContent='错误：'+(s.error||'未知错误')}
  }catch(e){}
}
function setProgress(p,msg){p=Math.max(0,Math.min(100,Math.round(p)));curPct=p;bar.style.width=p+'%';pct.textContent=p+'%';if(msg)st.textContent=msg}
async function loadEps(){try{let j=await (await fetch('/api/episodes')).json();eps.innerHTML=j.map(e=>'<option value="'+e.name+'">'+e.name+(e.title?' · '+e.title:'')+'</option>').join('');vout.textContent='选择分集后点击「生产视频」…'}catch(e){vout.textContent='加载分集列表失败'}}
vbtn.onclick=async()=>{
  if(!eps.value){vout.textContent='请先选择分集';return}
  if(vtimer){clearInterval(vtimer);vtimer=null}
  vbtn.disabled=true;vout.textContent='';vpg.style.display='block';setVProgress(0,'正在提交任务…');
  let fd=new FormData();fd.append('episode',eps.value);
  let r=await fetch('/api/video',{method:'POST',body:fd});
  if(!r.ok){let j=await r.json().catch(()=>({}));vout.textContent='错误：'+(j.error||r.status);vbtn.disabled=false;return}
  let {task_id}=await r.json();
  vtimer=setInterval(()=>pollVideo(task_id),800);pollVideo(task_id);
};
async function pollVideo(id){
  try{
    let r=await fetch('/api/task/'+id);let s=await r.json();
    setVProgress(s.progress||0,s.message||'');
    if(s.status==='done'){clearInterval(vtimer);vtimer=null;vbtn.disabled=false;setVProgress(100,'完成');let v=s.result.video||'';vout.textContent='成片：'+v+'\\n'+JSON.stringify(s.result,null,2)}
    else if(s.status==='error'){clearInterval(vtimer);vtimer=null;vbtn.disabled=false;setVProgress(vcurPct,'出错');vout.textContent='错误：'+(s.error||'未知错误')}
  }catch(e){}
}
function setVProgress(p,msg){p=Math.max(0,Math.min(100,Math.round(p)));vcurPct=p;vbar.style.width=p+'%';vpct.textContent=p+'%';if(msg)vst.textContent=msg}
loadEps();
</script></main></html>'''
@router.get('/',response_class=HTMLResponse)
def index(): return INDEX
@router.get('/api/health')
def health(request: Request):
    return {'status': 'ok', 'database': str(request.app.state.root / 'database/studio.db')}


def public_task(task):
    return {**task, 'status': {'succeeded': 'done', 'failed': 'error', 'interrupted': 'error'}.get(
        task['state'], task['state'],
    )}


def submit_task(request, kind, inputs, resource_key=None):
    try:
        task_id = request.app.state.task_service.submit(kind, inputs, resource_key=resource_key)
    except (TaskQueueFull, TaskConflict, TaskServiceUnavailable) as error:
        status = 429 if isinstance(error, TaskQueueFull) else 409 if isinstance(error, TaskConflict) else 503
        headers = {'Retry-After': '1'} if status == 429 else None
        return JSONResponse(status_code=status, content={'error': str(error)}, headers=headers)
    return {'task_id': task_id}


@router.post('/api/import')
async def import_book(request: Request, file: UploadFile = File(...), book_name: str = Form(''),
                      episodes: int = Form(1)):
    name = Path(file.filename or 'novel.txt').name
    if name in ('', '.', '..'):
        return JSONResponse(status_code=400, content={'error': 'Invalid file name'})
    target = request.app.state.root / 'novels/input' / f'{uuid.uuid4().hex}_{name}'
    try:
        target.write_bytes(await file.read())
        response = submit_task(request, 'import', {
            'path': str(target), 'original_filename': name,
            'book_name': book_name or Path(name).stem, 'episodes': max(1, min(100, episodes)),
        })
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    if isinstance(response, JSONResponse):
        target.unlink(missing_ok=True)
    return response


@router.get('/api/task/{task_id}')
def task_status(task_id: str, request: Request):
    task = request.app.state.task_store.get(task_id)
    if task is None:
        return JSONResponse(status_code=404, content={'error': 'task not found'})
    return public_task(task)


@router.get('/api/tasks')
def task_history(request: Request, limit: int = Query(20, ge=1, le=100)):
    return [public_task(task) for task in request.app.state.task_store.recent(limit)]


@router.get('/api/episodes')
def episodes(request: Request):
    d=request.app.state.root/'episodes'
    out=[]
    for p in sorted(d.glob('*.json')):
        try:
            data=json.loads(p.read_text(encoding='utf-8'))
            out.append({'name':p.name,'book_id':data.get('book_id'),'episode':data.get('episode'),
                        'title':data.get('title',''),'scenes':len(data.get('scenes',[]))})
        except Exception:
            out.append({'name':p.name,'book_id':None,'episode':None,'title':'','scenes':0})
    return out

@router.post('/api/video')
async def make_video(request: Request, episode:str=Form('')):
    if not episode:return JSONResponse(status_code=400,content={'error':'未指定分集'})
    ep_path=request.app.state.root/'episodes'/Path(episode).name
    if not ep_path.is_file():return JSONResponse(status_code=404,content={'error':'分集不存在'})
    return submit_task(request, 'video', {'path': str(ep_path)}, resource_key=f'video:{ep_path.resolve()}')


@router.get('/api/books')
def books(request: Request):
    with connect(request.app.state.root/'database/studio.db') as c:return [dict(r) for r in c.execute('SELECT * FROM books ORDER BY id DESC').fetchall()]
@router.get('/api/books/{book_id}')
def book(book_id:int, request: Request):
    with connect(request.app.state.root/'database/studio.db') as c:
        b=c.execute('SELECT * FROM books WHERE id=?',(book_id,)).fetchone()
        if not b:return JSONResponse(status_code=404,content={'error':'book not found'})
        return {'book':dict(b),'chapters':[dict(r) for r in c.execute('SELECT id,chapter_no,title,summary,importance FROM chapters WHERE book_id=?',(book_id,))],'characters':[dict(r) for r in c.execute('SELECT * FROM characters WHERE book_id=?',(book_id,))],'events':[dict(r) for r in c.execute('SELECT * FROM events WHERE book_id=?',(book_id,))],'foreshadows':[dict(r) for r in c.execute('SELECT * FROM foreshadows WHERE book_id=?',(book_id,))]}


def create_app(root=None, settings=None, *, executor_factory=ThreadPoolExecutor):
    project_root = Path(root or ROOT).resolve()

    @asynccontextmanager
    async def lifespan(application):
        config_path = project_root / 'config/settings.json'
        configuration = settings if settings is not None else (
            json.loads(config_path.read_text(encoding='utf-8')) if config_path.exists() else {}
        )

        def import_worker(inputs, progress):
            return WorkflowImporter(project_root, settings=configuration).run(
                Path(inputs['path']), inputs['book_name'], episodes=inputs['episodes'], progress=progress,
            )

        def video_worker(inputs, progress):
            return VideoPipeline(project_root, settings=configuration).run(Path(inputs['path']), progress=progress)

        store = TaskStore(project_root / 'database/tasks.db')
        service = TaskService(store, {'import': import_worker, 'video': video_worker},
                              executor_factory=executor_factory, **task_options(configuration))
        service.start()
        try:
            init_db(project_root / 'database/studio.db')
            for folder in ('logs', 'novels/input', 'episodes'):
                (project_root / folder).mkdir(parents=True, exist_ok=True)
            application.state.task_store = store
            application.state.task_service = service
            yield
        finally:
            await run_in_threadpool(service.shutdown)

    application = FastAPI(title='AI Novel Studio Workflow Core', version='1.0', lifespan=lifespan)
    application.state.root = project_root
    application.include_router(router)
    return application


app = create_app()
