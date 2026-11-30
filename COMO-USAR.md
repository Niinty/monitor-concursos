# 📖 Manual do Monitor de Concursos

Este manual foi feito para você conseguir **usar e ajustar o monitor sozinho**, sem precisar
do Claude e sem saber programar. Vá com calma, um passo de cada vez.

---

## 1. Como funciona (em 30 segundos)

```
  3x por dia (≈ 7h, 12h, 18h)
          │
          ▼
  O GitHub liga o monitor  ──►  ele visita as fontes  ──►  filtra o que é FEDERAL
  (de graça, sozinho)           (Diário Oficial,           + BH/região ou nacional
                                 Google Notícias,           + edital/inscrições/previsão
                                 PCI, blogs, UFMG...)              │
                                                                   ▼
                     📱 notificação no app ntfy  ◄──  só o que for NOVO
                     🌐 painel atualizado
```

- Ele **não usa o Claude**. Funciona mesmo sem créditos.
- **⭐ Favoritos** (TRT-3, TRF-6, CNU, UFMG, CEFET-MG, IFMG): avisa **tudo** — previsão, banca,
  edital, inscrições, prova, gabarito, resultado.
- **Outros concursos federais:** avisa **só quando sai edital ou abrem inscrições**.
  As previsões deles ficam no painel, sem notificar.
- Ele **lembra** o que já avisou, então não manda a mesma coisa duas vezes.
- Se uma fonte (site) parar de funcionar, ele **avisa** e continua com as outras.
- Toda segunda de manhã chega um **"estou funcionando"** com o resumo da semana.

---

## 2. Primeira configuração (só uma vez)

### 2.1 App ntfy no celular ✅ (você já fez)
App **ntfy** → **+** → tópico `concursos-jean-n6d05xedj2` → **Subscribe**.

> Dica (Android): segure a notificação → configurações → deixe o canal "prioridade alta"
> com som. Assim os editais com ⭐ chamam mais atenção.

### 2.2 Ligar o painel (a página com a lista)
1. Abra **github.com/Niinty/monitor-concursos**
2. Clique em **Settings** (engrenagem, no topo do repositório)
3. No menu da esquerda, clique em **Pages**
4. Em **Source**, escolha **Deploy from a branch**
5. Em **Branch**, escolha **main** e, do lado, a pasta **/docs** → **Save**
6. Espere uns 2 minutos e abra: **https://niinty.github.io/monitor-concursos/**

> No celular, abra o painel no navegador e use **"Adicionar à tela inicial"**.
> Ele vira um "aplicativo" com ícone 🔎.

### 2.3 Testar se a notificação chega
1. No repositório, clique na aba **Actions**
   (se aparecer um botão verde pedindo para habilitar, clique nele)
2. À esquerda, clique em **Monitor de Concursos**
3. À direita, clique em **Run workflow** → em "O que fazer" escolha **notificacao-teste**
4. Clique no botão verde **Run workflow**
5. Em 1 a 2 minutos deve chegar no celular: **"🔔 Teste do monitor de concursos"**

---

## 3. No dia a dia

### O que chega no celular

| Notificação | O que significa |
|---|---|
| **⭐ TRT-3 — Inscrições/edital** | Um **favorito** teve edital publicado / inscrições abertas. Prioridade máxima. |
| **⭐ TRT-3 — Previsto/autorizado** | Novidade de um favorito: autorização, banca definida, edital em breve |
| **⭐ TRT-3 — Em andamento** | Favorito: local de prova, gabarito, resultado, convocação |
| **🎯 Banco do Brasil — Inscrições/edital** | Edital de outro órgão que **fala da sua área** (TI, Analista Judiciário…) |
| **INSS — Inscrições/edital** | Edital/inscrições de outro concurso federal (BH/região ou nacional) |
| **📋 Mais 5 novidades** | Quando aparecem muitas de uma vez, o resto vem num resumo |
| **⚠️ Fonte com problema** | Um site parou de responder 3 vezes seguidas (as outras fontes seguem normais) |
| **📅 Resumo semanal** | Toda segunda: "estou funcionando" + números da semana |

Toque na notificação para abrir a notícia/edital. O botão **Painel** abre a lista completa.

O local aparece assim:
- 📍 **BH e região** — Grande BH, Lagoa Santa, Sete Lagoas, Betim, Contagem…
- 📍 **Perto de BH** — até ~120 km (Ouro Preto, Divinópolis, Itabirito…)
- 📍 **MG (confira a lotação)** — o concurso é em Minas, mas confira se tem vaga em BH
- 🇧🇷 **Nacional** — concurso do Brasil todo (INSS, PF, Banco do Brasil, CNU…), que costuma ter vaga em BH

### Onde ver a lista completa
- **Painel:** https://niinty.github.io/monitor-concursos/ (filtros: Abertos, ⭐ Favoritos, Previstos, 🎯 Minha área)
- **No GitHub:** a página inicial do repositório mostra os últimos 40 encontrados

> ⚠️ O monitor **encontra e avisa**. Sempre confira o **edital oficial** antes de se inscrever
> (datas, requisitos e lotação podem mudar).

---

## 4. Atualizações manuais (sem precisar do Claude)

### 4.1 Mandar verificar AGORA
**Actions** → **Monitor de Concursos** → **Run workflow** → deixe **normal** → **Run workflow**.

Pelo celular: abra no navegador
`github.com/Niinty/monitor-concursos/actions/workflows/monitor.yml`
(ou toque em **▶ Verificar agora** no painel).

Os modos do botão:
- **normal** — verificação de verdade (igual às automáticas)
- **notificacao-teste** — só manda uma notificação de teste
- **teste** — procura tudo, mas **não avisa nem salva** (bom para testar mudanças)

### 4.2 Como editar o config.yaml
Tudo que o monitor procura fica no arquivo **`config.yaml`**.

1. No repositório, clique em **config.yaml**
2. Clique no **lápis ✏️** (Edit this file)
3. Faça a mudança (veja as receitas abaixo)
4. Clique em **Commit changes…** → **Commit changes**

Ao salvar, o monitor **roda sozinho** uma vez para testar.
Se você digitou algo errado, chega no celular: **"⚠️ Erro no config.yaml"** dizendo a linha.

**Regras de ouro:**
- Use **espaços**, nunca TAB. Copie uma linha parecida e só troque o texto.
- Textos ficam entre aspas: `- "Analista de Dados"`
- Acento e maiúscula tanto faz.

### 4.3 Receitas prontas

**⭐ Adicionar ou tirar um favorito** — procure `favoritos:` (bem no começo do arquivo):
```yaml
favoritos:
  - "TRT-3"
  - "TRF-6"
  - "TRE-MG"                   # ← novo favorito
```
Escreva a sigla do jeito que aparece na lista `orgaos:` (ex.: "INSS", "Banco do Brasil",
"TRE-MG"). Para tirar um favorito, apague a linha dele.

**a) Adicionar uma palavra da sua área (ganha 🎯)** — procure `minha_area:` e acrescente:
```yaml
minha_area:
  - "Tecnologia da Informação"
  - "Analista de Dados"        # ← nova linha
```

**b) Parar de receber um tipo de vaga** — procure `ignorar:` e acrescente:
```yaml
ignorar:
  - "Magistério Superior"
  - "Médico"                   # ← não quero vagas de médico
```
E para **voltar a receber** algo (ex.: vagas de professor), apague a linha correspondente.

**c) Adicionar um órgão federal que ele não conhece** — no fim da lista `orgaos:` copie um bloco:
```yaml
  - nome: "Anatel"
    nacional: sim
    termos: ["Anatel", "Agência Nacional de Telecomunicações"]
```
Use `bh: sim` se o órgão fica em BH (aí não precisa a notícia citar a cidade).

**d) Vigiar a página de concursos de um órgão** — no fim de `fontes:` copie:
```yaml
  - nome: "TRE-MG — concursos"
    tipo: pagina
    ativo: sim
    url: "https://endereco-da-pagina-de-concursos"
    orgao: "TRE-MG (Justiça Eleitoral)"
```
O monitor guarda os links que já existem e avisa quando aparecer **um link novo** de
edital de abertura. (O `orgao` precisa ser igual a um `nome` da lista de órgãos.)

**e) Adicionar o "feed" de um site** (endereço que termina em `/feed/` ou `.xml`):
```yaml
  - nome: "Nome do site"
    tipo: rss
    ativo: sim
    url: "https://site.com.br/feed/"
```

**f) Adicionar uma busca no Google Notícias** — dentro da fonte "Google Notícias", em `buscas:`:
```yaml
      - 'concurso (Anatel OR ANAC) edital'
```
(Use aspas simples por fora e duplas por dentro, como nas outras linhas.)

**g) Pausar uma fonte** — troque `ativo: sim` por `ativo: nao`.

**h) Mudar os horários** — abra `.github/workflows/monitor.yml` → lápis ✏️.
As linhas `cron` usam o horário de Londres (UTC), que é **Brasília + 3 horas**:
```yaml
    - cron: '7 10 * * *'   # 07:07 em Brasília
    - cron: '7 15 * * *'   # 12:07
    - cron: '7 21 * * *'   # 18:07
```
Para 9h em vez de 7h, troque `10` por `12`. Para uma 4ª verificação, copie uma linha.

**i) Pausar o monitor inteiro** — **Actions** → **Monitor de Concursos** → botão **⋯**
(canto direito) → **Disable workflow**. Para voltar: mesmo lugar → **Enable workflow**.

**j) Desfazer uma mudança que deu errado** — abra o arquivo → **History** (relógio) →
clique na versão anterior → copie o conteúdo → edite o arquivo atual e cole por cima.

### 4.4 Quantas notificações?
No `config.yaml`, parte `notificacao:` e `filtros:`:
- `max_por_verificacao: 6` → máximo de avisos separados por verificação
- `avisar_nas_fases: [aberto]` → para os **não favoritos**, só edital/inscrições.
  Troque por `[aberto, previsto]` se quiser saber também das previsões deles.
- `favoritos_avisar_nas_fases: [aberto, previsto, andamento]` → tire `andamento` se não
  quiser avisos de gabarito/resultado dos favoritos
- `nao_repetir_por_dias: 10` / `favoritos_nao_repetir_por_dias: 3` → quantos dias sem repetir
  aviso do mesmo órgão na mesma fase

---

## 5. Problemas e soluções

**Não chega nenhuma notificação**
1. Faça o teste da parte 2.3.
2. Confira se o tópico no app ntfy é **exatamente** `concursos-jean-n6d05xedj2`.
3. No celular, veja se o ntfy tem permissão de notificação e não está em "economia de bateria".
4. Lembre: o monitor só avisa o que é **novo**. Dias sem aviso são normais.

**Chegou "⚠️ Fonte com problema"**
Normal de vez em quando (site fora do ar). Se durar mais de 3 dias:
- Abra a página da fonte no navegador. Se mudou de endereço, atualize o `url` no `config.yaml`.
- Se o site bloqueou o monitor, pause a fonte (`ativo: nao`). As outras cobrem.
- Chega "✅ Fonte voltou" quando ela volta sozinha.

**Chegou "❌ O monitor deu erro" ou "Monitor de concursos falhou"**
Toque na notificação para ver os detalhes. Se for uma vez só, ignore: ele tenta de novo
na próxima. Se repetir, desfaça a última mudança no `config.yaml` (receita 4.3-j).

**O painel diz "⚠️ atrasado"**
Veja a aba **Actions**. Se aparecer uma faixa dizendo que o agendamento foi desativado,
clique em **Enable workflow**. (O GitHub desativa agendamentos de repositórios parados
há 60 dias — como o monitor salva resultados a cada verificação, isso não deve acontecer.)

**Por que o Diário Oficial e o TRF-6 estão pausados?**
Os dois sites recusam acessos vindos dos servidores do GitHub (que ficam nos EUA).
Testei e não tem jeito por lá. Não faz falta grave: quando sai um edital no Diário Oficial,
ele aparece em poucas horas no Google Notícias, no PCI e nas páginas da UFMG/CEFET/IFMG/TRT-3,
que o monitor vigia. (Se um dia você rodar o monitor no seu PC, aqui no Brasil, dá para ligar
os dois trocando `ativo: nao` por `ativo: sim`.)

**Recebo coisas que não interessam**
Use a receita **b** (ignorar). Se for um órgão inteiro, apague o bloco dele em `orgaos:`.

**Deixei de receber algo que devia**
Veja no painel em **Tudo** se ele achou. Se achou mas não avisou, provavelmente não era
favorito e a fase era "Previsto" ou "Em andamento" — se quiser acompanhar tudo desse órgão,
coloque-o nos favoritos. Se nem achou, acrescente uma busca no Google Notícias (receita **f**)
ou vigie a página do órgão (receita **d**).

---

## 6. Telegram (opcional, se preferir ao ntfy)

1. No Telegram, fale com **@BotFather** → `/newbot` → dê um nome → ele te dá um **token**.
2. Mande qualquer mensagem para o seu bot novo.
3. Abra no navegador: `https://api.telegram.org/bot<TOKEN>/getUpdates` e anote o número
   em `"chat":{"id": ...}`.
4. No GitHub: **Settings** → **Secrets and variables** → **Actions** → **New repository secret**:
   - `TELEGRAM_TOKEN` = o token
   - `TELEGRAM_CHAT_ID` = o número
5. No `config.yaml`, troque `telegram: nao` por `telegram: sim`.

> **Privacidade extra (opcional):** o nome do tópico do ntfy está no `config.yaml`, que é
> público. Se quiser escondê-lo, crie também um secret `NTFY_TOPICO` com o mesmo nome
> (ou um novo — aí assine o novo no app). O secret tem prioridade sobre o arquivo.

---

## 7. Mapa dos arquivos

| Arquivo | Para que serve | Mexer? |
|---|---|---|
| `config.yaml` | Palavras, órgãos, cidades, fontes, notificação | ✅ Sim, à vontade |
| `.github/workflows/monitor.yml` | Horários das verificações | Só para mudar horário |
| `monitor.py` | O "motor" do monitor | ❌ Não precisa |
| `docs/index.html` | O painel | ❌ |
| `docs/dados.json`, `dados/estado.json`, `README.md` | Atualizados sozinhos a cada verificação | ❌ |
| `COMO-USAR.md` | Este manual | — |

---

## 8. Limites (para ser honesto)

- O GitHub às vezes atrasa a verificação em alguns minutos (até ~1 hora em dias cheios).
- Sites podem mudar ou bloquear robôs; por isso há várias fontes cobrindo as mesmas coisas.
- O filtro é por palavras: pode deixar passar algo raro ou avisar algo que não serve.
  Ajuste com as receitas da parte 4.
- O monitor não substitui o edital: **confira sempre a fonte oficial**.
