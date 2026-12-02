import { chromium, Page } from 'playwright';
import fs from 'node:fs/promises';
import path from 'node:path';

type Config = { url: string; output: string; maxPages?: number };
type Finding = { severity: 'critical'|'high'|'medium'|'low'|'info'; category: string; title: string; detail: string; page: string; evidence?: string };
const cfg = JSON.parse(await fs.readFile(process.argv[2], 'utf8')) as Config;
const base = new URL(cfg.url);
const output = path.resolve(cfg.output);
await fs.mkdir(path.join(output, 'screenshots'), { recursive: true });
const browser = await chromium.launch({ headless: true });
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, ignoreHTTPSErrors: true });
const page = await context.newPage();
const findings: Finding[] = [];
const visited = new Set<string>();
const queue = [base.href];
const pages: Array<{url:string; title:string; screenshot:string; links:number; buttons:number; forms:number}> = [];
const consoleErrors: string[] = [];
page.on('pageerror', e => consoleErrors.push(e.message));
page.on('console', msg => { if (msg.type() === 'error') consoleErrors.push(msg.text()); });
page.on('response', res => {
  if (res.status() >= 400) findings.push({severity: res.status() >= 500 ? 'high':'medium', category:'HTTP', title:`Resposta HTTP ${res.status()}`, detail:`${res.request().method()} ${res.url()}`, page: page.url()});
});
page.on('requestfailed', req => findings.push({severity:'medium', category:'Rede', title:'Requisição falhou', detail:`${req.url()} — ${req.failure()?.errorText ?? 'erro de rede'}`, page:page.url()}));
const safeControl = (s: string) => !/(delete|remove|destroy|logout|sign.?out|pay|purchase|buy|checkout|transfer|send|submit|excluir|apagar|remover|sair|pagar|comprar|finalizar|enviar|transferir|assinar)/i.test(s);
const seenFindings = new Set<string>();
function add(f: Finding) { const key = `${f.category}|${f.title}|${f.page}|${f.detail}`; if (!seenFindings.has(key)) { seenFindings.add(key); findings.push(f); } }
try {
  while(queue.length && visited.size < Math.min(cfg.maxPages ?? 6, 10)) {
    const url = queue.shift()!;
    if (visited.has(url)) continue;
    visited.add(url);
    try {
      await page.goto(url, { waitUntil:'domcontentloaded', timeout:25000 });
      await page.waitForTimeout(800);
      const pageUrl = page.url();
      const safeName = `page-${pages.length+1}.png`;
      const shot = path.join('screenshots', safeName);
      await page.screenshot({path:path.join(output, shot), fullPage:true, animations:'disabled'});
      const details = await page.evaluate(() => {
        const visible = (el: Element) => { const r=el.getBoundingClientRect(), s=getComputedStyle(el); return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none'; };
        const links = [...document.querySelectorAll('a[href]')].filter(visible).map(a=>({href:(a as HTMLAnchorElement).href,text:(a.textContent||'').trim()}));
        const buttons = [...document.querySelectorAll('button,[role=button],input[type=button],input[type=submit]')].filter(visible).map(e=>({text:((e as HTMLElement).innerText||(e as HTMLInputElement).value||'').trim(),label:e.getAttribute('aria-label')||''}));
        const forms = [...document.forms].filter(visible).map(f=>({fields:[...f.querySelectorAll('input,textarea,select')].map(e=>({type:(e as HTMLInputElement).type||e.tagName.toLowerCase(),name:(e as HTMLInputElement).name, label:e.getAttribute('aria-label')||e.getAttribute('placeholder')||''}))}));
        const unlabeled = [...document.querySelectorAll('input:not([type=hidden]),textarea,select,button')].filter(visible).filter(e=>!e.getAttribute('aria-label')&&!e.getAttribute('aria-labelledby')&&!e.closest('label')&&!(e as HTMLElement).innerText?.trim()&&!(e as HTMLInputElement).placeholder);
        const brokenImages=[...document.images].filter(img=>!img.complete||img.naturalWidth===0).map(img=>img.src);
        return {title:document.title,bodyText:(document.body?.innerText||'').trim(),links,buttons,forms,unlabeled:unlabeled.length,headings:[...document.querySelectorAll('h1')].filter(visible).length,overflow:document.documentElement.scrollWidth>innerWidth+2,brokenImages};
      });
      if (!details.bodyText) add({severity:'medium',category:'Conteúdo',title:'Página sem conteúdo visível',detail:'O documento não apresentou texto visível após o carregamento.',page:pageUrl,evidence:shot});
      if (details.overflow) add({severity:'low',category:'Visual',title:'Conteúdo ultrapassa a largura da tela',detail:'A largura do documento excede o viewport desktop configurado.',page:pageUrl,evidence:shot});
      for (const img of details.brokenImages.slice(0,10)) add({severity:'low',category:'Visual',title:'Imagem quebrada ou não carregada',detail:img,page:pageUrl,evidence:shot});
      if (!details.title) add({severity:'low',category:'Acessibilidade',title:'Página sem título',detail:'O documento não define um título HTML.',page:pageUrl,evidence:shot});
      if (!details.headings) add({severity:'low',category:'Acessibilidade',title:'Nenhum título principal encontrado',detail:'Não foi encontrado um elemento H1 visível.',page:pageUrl,evidence:shot});
      if (details.unlabeled) add({severity:'low',category:'Acessibilidade',title:`${details.unlabeled} controle(s) sem rótulo detectável`,detail:'Campos ou botões visíveis não têm nome acessível ou texto associado.',page:pageUrl,evidence:shot});
      if (details.buttons.length + details.links.length + details.forms.length === 0) add({severity:'info',category:'Exploração',title:'Poucos controles interativos detectados',detail:'Nenhum link, botão ou formulário visível foi identificado.',page:pageUrl,evidence:shot});
      for (const l of details.links) {
        if (!l.href || l.href.startsWith('mailto:') || l.href.startsWith('tel:') || l.href.startsWith('javascript:')) continue;
        try { const u = new URL(l.href); if (u.origin === base.origin && !visited.has(u.href) && !queue.includes(u.href) && u.pathname !== '/logout' && u.pathname !== '/signout') queue.push(u.href); } catch {}
      }
      // Fill only non-sensitive fields with synthetic values; never submit forms.
      const fields = page.locator('input:not([type=hidden]), textarea, select');
      for (let i=0; i<Math.min(await fields.count(), 12); i++) {
        const field = fields.nth(i); if (!await field.isVisible().catch(()=>false)) continue;
        const type = (await field.getAttribute('type')||'text').toLowerCase();
        const name = `${await field.getAttribute('name')||''} ${await field.getAttribute('autocomplete')||''} ${await field.getAttribute('placeholder')||''}`.toLowerCase();
        if (/(password|email|tel|credit|card|cvv|ssn|cpf|token|secret|file|date)/.test(type+' '+name)) continue;
        try { if (type==='checkbox' || type==='radio') continue; if (type==='select-one') await field.selectOption({index:1}).catch(()=>{}); else await field.fill('ARA 701 teste').catch(()=>{}); } catch {}
      }
      // Exercise harmless, local interactions and record navigation/state changes.
      for (let i=0; i<Math.min(details.buttons.length, 6); i++) {
        const label = details.buttons[i].text || details.buttons[i].label;
        if (!label || !safeControl(label)) continue;
        const button = page.getByRole('button', {name:label, exact:true}).first();
        try { if (await button.isVisible() && await button.isEnabled()) await button.click({timeout:1200}); } catch {}
      }
      pages.push({url:pageUrl,title:details.title||'(sem título)',screenshot:shot,links:details.links.length,buttons:details.buttons.length,forms:details.forms.length});
    } catch (e:any) { add({severity:'high',category:'Navegação',title:'Não foi possível abrir a página',detail:e?.message||String(e),page:url}); }
  }
  for(const err of [...new Set(consoleErrors)]) add({severity:'medium',category:'JavaScript',title:'Erro no console',detail:err.slice(0,800),page:base.href});
} finally { await browser.close(); }
const report = {schemaVersion:1,startedAt:new Date().toISOString(),target:base.href,summary:{pages:pages.length,findings:findings.length,critical:findings.filter(f=>f.severity==='critical').length,high:findings.filter(f=>f.severity==='high').length,medium:findings.filter(f=>f.severity==='medium').length,low:findings.filter(f=>f.severity==='low').length},pages,findings};
await fs.writeFile(path.join(output,'report.json'), JSON.stringify(report,null,2));
