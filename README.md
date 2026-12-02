<div align="center">
  <img src="assets/ara-701-logo.png" width="420" alt="ARA 701">
  <h1>ARA 701 · Auto Tester</h1>
  <p><strong>Seu aplicativo, testado como uma pessoa usaria.</strong></p>
  <p>Exploração automatizada de interfaces • evidências visuais • relatório acionável</p>
  <p>
    <img src="https://img.shields.io/badge/Playwright-browser%20automation-45ba8a?style=for-the-badge&logo=playwright&logoColor=white" alt="Playwright">
    <img src="https://img.shields.io/badge/TypeScript-test%20runner-3178c6?style=for-the-badge&logo=typescript&logoColor=white" alt="TypeScript">
    <img src="https://img.shields.io/badge/Python-API%20%26%20reports-3776ab?style=for-the-badge&logo=python&logoColor=white" alt="Python">
  </p>
</div>

## Visão geral

O ARA 701 recebe uma URL ou um repositório Git, abre a aplicação em um navegador real e percorre fluxos comuns de navegação. Ele registra links, botões, formulários, erros do console e falhas de rede, captura screenshots e reúne tudo em um relatório HTML e JSON. A análise por LLM e a abertura de issues no GitHub são integrações opcionais.

![Painel de auditoria ARA 701](assets/dashboard-preview.svg)

### Fluxo de uma auditoria

![Demonstração do fluxo ARA 701](assets/ara-701-demo.gif)

## Recursos

- Auditoria por URL ou repositório Git clonado em diretório temporário.
- Exploração Playwright em Chromium com viewport desktop e captura da página inicial.
- Inventário de navegação, botões e campos; validação de links internos, envio de formulários simples e controles seguros.
- Registro de erros JavaScript, respostas HTTP 4xx/5xx, falhas de requisição, links quebrados e elementos sem rótulo acessível.
- Screenshots por página e evidência associada a cada problema.
- Relatório interativo no painel, além de `report.html` e `report.json` para baixar/arquivar.
- Análise opcional de cenários via endpoint compatível com OpenAI.
- Criação opcional de issue em um repositório GitHub quando a auditoria detectar problemas.

## Painel

O painel apresenta o progresso da execução, resumo por severidade e uma lista de descobertas com screenshots. A interface se adapta a telas menores.

![Detalhe da interface](assets/report-preview.svg)

## Componentes

| Diretório | Responsabilidade |
|---|---|
| `app/` | API FastAPI, fila de execuções e interface web. |
| `runner/` | Explorador de navegador em TypeScript e Playwright. |
| `assets/` | Marca e prévias do produto usadas neste README. |
| `examples/` | Exemplo de configuração local. |

## Tecnologias

**Playwright · TypeScript · Python · FastAPI · HTML/CSS/JavaScript**

O LLM é opcional: o ARA 701 executa a heurística local sem enviar conteúdo para serviços externos. Para ativá-lo, configure um endpoint OpenAI-compatible. O token do GitHub só é usado se a opção de issue estiver marcada.

## Privacidade e segurança

- As auditorias são executadas a pedido e os resultados ficam em `data/runs/`.
- O repositório informado é clonado temporariamente; o diretório temporário é removido ao fim do processo.
- O crawler não interage com controles que indiquem ações destrutivas, pagamentos, exclusão, logout ou envio de mensagens.
- Formulários são preenchidos com dados sintéticos e não são enviados quando aparentam envolver pagamento, autenticação ou dados sensíveis.
- Antes de usar em produção, rode apenas contra aplicações que você controla ou tem autorização para testar.
- Issues são criadas somente quando solicitadas, com token configurado e repositório de destino explícito.

## Licença

MIT — veja [LICENSE](LICENSE).

## Uso local

Requisitos: Python 3.11+, Node.js 20+ e Git (necessário para alvos de repositório). Na primeira auditoria, o serviço prepara o runner Playwright. O navegador Chromium deve estar instalado no ambiente Playwright.

```bash
python -m venv .venv
# Linux/macOS
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m playwright install chromium
uvicorn app.main:app --reload
```

Abra `http://127.0.0.1:8000`. Para ativar análise LLM, exporte `LLM_BASE_URL`, `LLM_API_KEY` e `LLM_MODEL` antes de iniciar o serviço. Para abrir issues, configure `GITHUB_TOKEN` e informe `usuario/repositorio` no painel.

### Limites da versão inicial

- A exploração fica limitada a 10 páginas do mesmo domínio e ao Chromium desktop.
- O modo repositório executa aplicações JavaScript com um script `dev`, `start` ou `preview` em `package.json`; também aceita HTML estático na raiz. Outros ecossistemas ainda não são iniciados automaticamente.
- O crawler usa regras heurísticas; fluxos com login, dados específicos, CAPTCHA e cenários de negócio exigem configuração adicional.
- A verificação visual nesta versão salva screenshots e detecta sinais básicos de interface/acessibilidade. Comparação visual pixel a pixel e análise multimodal de screenshots não estão incluídas.
- Os achados são sugestões para revisão humana e podem incluir falsos positivos.
