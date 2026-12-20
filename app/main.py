from __future__ import annotations
import json, os, re, shutil, subprocess, tempfile, threading, time, uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
import requests
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / 'data' / 'runs'
RUNS.mkdir(parents=True, exist_ok=True)
app = FastAPI(title='ARA 701 Auto Tester', version='1.0.0')
app.mount('/assets', StaticFiles(directory=ROOT / 'assets'), name='assets')
app.mount('/runs', StaticFiles(directory=RUNS), name='runs')
JOBS: dict[str, dict] = {}
LOCK = threading.Lock()

class AuditRequest(BaseModel):
    source_type: str = Field(pattern='^(url|repo)$')
    target: str = Field(min_length=6, max_length=2048)
    max_pages: int = Field(default=6, ge=1, le=10)
    allow_repo_execution: bool = False
    create_issue: bool = False
    github_repo: str | None = None


def valid_http_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme in {'http', 'https'} and bool(parsed.netloc)


def set_progress(run_id: str, **kwargs):
    with LOCK: JOBS[run_id].update(kwargs)


def start_audit(run_id: str, req: AuditRequest, run_dir: Path):
    work = None
    server = None
    try:
        target = req.target.strip()
        if req.source_type == 'repo':
            if not req.allow_repo_execution:
                raise ValueError('Confirme que confia no repositório para permitir a instalação e execução do projeto.')
            if not (target.startswith('https://') or target.startswith('http://') or target.startswith('git@')):
                raise ValueError('Informe a URL Git do repositório.')
            work = Path(tempfile.mkdtemp(prefix='ara701-repo-'))
            set_progress(run_id, status='running', stage='Clonando repositório', progress=8)
            clone = subprocess.run(['git','clone','--depth','1',target,str(work/'source')],capture_output=True,text=True,timeout=120)
            if clone.returncode: raise RuntimeError(clone.stderr[-1200:] or 'Falha ao clonar repositório.')
            source = work/'source'
            pkg = source/'package.json'
            if pkg.exists():
                package = json.loads(pkg.read_text(encoding='utf-8'))
                scripts = package.get('scripts',{})
                script_name = next((x for x in ('dev','start','preview') if x in scripts), None)
                if not script_name: raise RuntimeError('package.json encontrado, mas não há script dev/start/preview reconhecido.')
                set_progress(run_id, stage='Instalando dependências e iniciando aplicação', progress=20)
                lock = next((n for n in ('package-lock.json','npm-shrinkwrap.json') if (source/n).exists()), None)
                install_cmd = ['npm','ci'] if lock else ['npm','install','--no-audit','--no-fund']
                install = subprocess.run(install_cmd,cwd=source,capture_output=True,text=True,timeout=600)
                if install.returncode: raise RuntimeError('Instalação npm falhou: '+install.stderr[-1000:])
                port = 4173
                env = {**os.environ,'PORT':str(port),'HOST':'127.0.0.1'}
                server = subprocess.Popen(['npm','run',script_name,'--','--host','127.0.0.1','--port',str(port)],cwd=source,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                for _ in range(60):
                    if server.poll() is not None: raise RuntimeError('O servidor do projeto encerrou durante a inicialização.')
                    try:
                        if requests.get(f'http://127.0.0.1:{port}',timeout=1).status_code < 500: break
                    except requests.RequestException: pass
                    time.sleep(1)
                else: raise RuntimeError('O servidor não ficou pronto em 60 segundos.')
                target = f'http://127.0.0.1:{port}'
            else:
                html = list(source.glob('*.html'))
                if not html: raise RuntimeError('MVP de repositório suporta aplicações web com package.json (script dev/start/preview) ou HTML estático na raiz.')
                port = 4173
                server = subprocess.Popen(['python','-m','http.server',str(port),'--bind','127.0.0.1'],cwd=source,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                time.sleep(1)
                target=f'http://127.0.0.1:{port}'
        if not valid_http_url(target): raise ValueError('A URL deve começar com http:// ou https://.')
        set_progress(run_id, stage='Explorando páginas com Playwright', progress=32)
        config = run_dir/'config.json'
        config.write_text(json.dumps({'url':target,'output':str(run_dir),'maxPages':req.max_pages}),encoding='utf-8')
        runner_dir = ROOT/'runner'
        if not (runner_dir/'node_modules').exists():
            set_progress(run_id, stage='Preparando Playwright', progress=24)
            install = subprocess.run(['npm','install','--no-audit','--no-fund'],cwd=runner_dir,capture_output=True,text=True,timeout=300)
            if install.returncode: raise RuntimeError('Não foi possível instalar Playwright: '+install.stderr[-1200:])
        result = subprocess.run(['npx','tsx','src/index.ts',str(config)],cwd=runner_dir,capture_output=True,text=True,timeout=300)
        if result.returncode: raise RuntimeError('O runner Playwright falhou: '+result.stderr[-1800:])
        report_path=run_dir/'report.json'
        report=json.loads(report_path.read_text(encoding='utf-8'))
        set_progress(run_id, stage='Gerando análise e relatório', progress=82)
        llm = analyze_with_llm(report)
        if llm: report['llm_analysis']=llm
        report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        write_report_html(run_dir,report)
        if req.create_issue:
            issue=publish_issue(report,req.github_repo)
            if issue: report['github_issue']=issue; report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8'); write_report_html(run_dir,report)
        set_progress(run_id,status='completed',stage='Auditoria concluída',progress=100,summary=report['summary'])
    except Exception as exc:
        set_progress(run_id,status='failed',stage='Falha na auditoria',progress=100,error=str(exc))
    finally:
        if server:
            server.terminate()
            try: server.wait(timeout=5)
            except subprocess.TimeoutExpired: server.kill()
        if work: shutil.rmtree(work,ignore_errors=True)


def analyze_with_llm(report):
    base=os.getenv('LLM_BASE_URL','').rstrip('/'); key=os.getenv('LLM_API_KEY'); model=os.getenv('LLM_MODEL','gpt-4o-mini')
    if not base or not key: return None
    try:
        payload={'model':model,'temperature':0.2,'messages':[{'role':'system','content':'Você é um analista de QA. A partir dos achados fornecidos, escreva em português um resumo curto e até 5 próximos passos. Não invente fatos. Retorne JSON com summary e next_steps.'},{'role':'user','content':json.dumps({'target':report['target'],'pages':report['pages'],'findings':report['findings']},ensure_ascii=False)}],'response_format':{'type':'json_object'}}
        r=requests.post(base+'/chat/completions',headers={'Authorization':f'Bearer {key}'},json=payload,timeout=45); r.raise_for_status()
        return json.loads(r.json()['choices'][0]['message']['content'])
    except Exception as exc: return {'error':f'Análise LLM indisponível: {str(exc)[:250]}'}


def publish_issue(report, repo):
    token=os.getenv('GITHUB_TOKEN','')
    if not token or not repo or not re.fullmatch(r'[\w.-]+/[\w.-]+',repo): return None
    top=report.get('findings',[])[:12]
    body='## ARA 701 — resultado da auditoria\n\n'+f"Alvo: `{report['target']}`\n\n"+f"Páginas: {report['summary']['pages']} · achados: {report['summary']['findings']}\n\n"+'\n'.join(f"- **[{f['severity'].upper()}] {f['title']}** — {f['detail'][:350]} (`{f['page']}`)" for f in top)
    r=requests.post(f'https://api.github.com/repos/{repo}/issues',headers={'Authorization':f'Bearer {token}','Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'},json={'title':f"ARA 701: {report['summary']['findings']} achado(s) em {urlparse(report['target']).netloc}",'body':body},timeout=20)
    r.raise_for_status(); data=r.json(); return {'url':data['html_url'],'number':data['number']}


def write_report_html(run_dir, report):
    data=json.dumps(report,ensure_ascii=False).replace('</','<\\/')
    template=(ROOT/'app'/'report.html').read_text(encoding='utf-8')
    (run_dir/'report.html').write_text(template.replace('/*REPORT_DATA*/',data),encoding='utf-8')

@app.get('/', response_class=HTMLResponse)
def home(): return (ROOT/'app'/'index.html').read_text(encoding='utf-8')

@app.post('/api/audits')
def create_audit(req: AuditRequest):
    if req.source_type=='url' and not valid_http_url(req.target): raise HTTPException(400,'Informe uma URL http:// ou https:// válida.')
    if req.create_issue and not req.github_repo: raise HTTPException(400,'Informe o repositório GitHub para a issue.')
    run_id=uuid.uuid4().hex[:12]; run_dir=RUNS/run_id; run_dir.mkdir(parents=True)
    with LOCK: JOBS[run_id]={'id':run_id,'status':'queued','stage':'Na fila','progress':0,'created_at':datetime.now(timezone.utc).isoformat()}
    threading.Thread(target=start_audit,args=(run_id,req,run_dir),daemon=True).start()
    return JOBS[run_id]

@app.get('/api/audits')
def list_audits():
    with LOCK: return list(JOBS.values())[::-1]

def valid_run_id(run_id: str) -> bool:
    return bool(re.fullmatch(r'[0-9a-f]{12}', run_id))

@app.get('/api/audits/{run_id}')
def get_audit(run_id: str):
    if not valid_run_id(run_id): raise HTTPException(404,'Auditoria não encontrada nesta sessão.')
    with LOCK: job=JOBS.get(run_id)
    if not job: raise HTTPException(404,'Auditoria não encontrada nesta sessão.')
    report=RUNS/run_id/'report.json'
    return {**job,'report':json.loads(report.read_text(encoding='utf-8')) if report.exists() else None}

@app.get('/api/audits/{run_id}/report')
def download_report(run_id: str):
    if not valid_run_id(run_id): raise HTTPException(404,'Relatório ainda não está pronto.')
    path=RUNS/run_id/'report.html'
    if not path.exists(): raise HTTPException(404,'Relatório ainda não está pronto.')
    return FileResponse(path,filename=f'ara-701-{run_id}-report.html')
