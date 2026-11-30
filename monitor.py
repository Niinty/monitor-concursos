#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MONITOR DE CONCURSOS FEDERAIS — BH E REGIÃO
===========================================

Roda sozinho no GitHub (3x por dia) e NÃO usa o Claude: funciona mesmo sem créditos.

O que ele faz, em ordem:
  1. Lê o config.yaml (fontes, palavras, canal de notificação)
  2. Visita cada fonte (Diário Oficial, Google Notícias, PCI, blogs, sites dos órgãos)
  3. Fica só com o que é FEDERAL + BH/região (ou nacional) + edital/inscrições/previsão
  4. Pula o que já foi avisado antes
  5. Manda notificação no celular (ntfy e, se quiser, Telegram)
  6. Atualiza o painel (docs/dados.json) e a lista do README.md

Uso no computador (opcional, precisa de Python):
  python monitor.py --modo teste          → procura e mostra na tela, sem notificar nem salvar
  python monitor.py --modo notificacao-teste → só manda uma notificação de teste
  python monitor.py                       → execução normal

Você normalmente NÃO precisa mexer neste arquivo. As regras ficam no config.yaml.
"""

import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
import traceback
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote_plus, urljoin, urlparse, urlunparse, parse_qsl, urlencode

import feedparser
import requests
import yaml
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

VERSAO = "1.0"
PASTA = Path(__file__).resolve().parent
ARQ_CONFIG = PASTA / "config.yaml"
ARQ_ESTADO = PASTA / "dados" / "estado.json"
ARQ_TESTE = PASTA / "dados" / "ultimo_teste.json"
ARQ_PAINEL = PASTA / "docs" / "dados.json"
ARQ_README = PASTA / "README.md"
FUSO = timezone(timedelta(hours=-3))  # Horário de Brasília (sem horário de verão)
NAVEGADOR = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

ROTULO_FASE = {"aberto": "Inscrições/edital", "previsto": "Previsto/autorizado",
               "andamento": "Em andamento", None: "Notícia"}
ROTULO_LOCAL = {"bh": "📍 BH e região", "perto": "📍 Perto de BH",
                "mg": "📍 MG (confira a lotação)", "nacional": "🇧🇷 Nacional (pode ter vaga em BH)"}
LIMITE_HISTORICO = 400
LIMITE_VISTOS_DIAS = 150
FALHAS_PARA_ALERTA = 3


# =============================================================================
#  Utilidades
# =============================================================================

def agora():
    return datetime.now(FUSO)


def log(msg):
    print(f"[{agora():%H:%M:%S}] {msg}", flush=True)


def normalizar(texto):
    """Minúsculas, sem acento, só letras/números separados por 1 espaço, com espaço nas pontas."""
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c)).lower()
    texto = re.sub(r"[^a-z0-9]+", " ", texto).strip()
    return f" {texto} "


def preparar_termos(lista):
    """Transforma a lista do config em algo rápido de procurar. 're:' no começo = expressão regular."""
    simples, regex = [], []
    for termo in lista or []:
        termo = str(termo).strip()
        if not termo:
            continue
        if termo.startswith("re:"):
            regex.append(re.compile(" " + termo[3:].strip()))
        else:
            n = normalizar(termo)
            if n.strip():
                simples.append(n)
    return simples, regex


def achar(texto_norm, termos):
    """Devolve o primeiro termo encontrado no texto (já normalizado) ou None."""
    simples, regex = termos
    for t in simples:
        if t in texto_norm:
            return t.strip()
    for r in regex:
        if r.search(texto_norm):
            return r.pattern.strip()
    return None


def limpar_html(texto):
    if not texto:
        return ""
    if "<" in texto and ">" in texto:
        texto = BeautifulSoup(texto, "html.parser").get_text(" ")
    texto = html.unescape(texto)
    return re.sub(r"\s+", " ", texto).strip()


def sim(valor):
    return str(valor).strip().lower() in ("sim", "s", "true", "yes", "1", "verdadeiro")


def url_canonica(url):
    try:
        p = urlparse(url.strip())
        query = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith(("utm_", "fbclid", "gclid"))]
        caminho = p.path.rstrip("/") or "/"
        return urlunparse((p.scheme.lower(), p.netloc.lower(), caminho, "", urlencode(query), ""))
    except Exception:
        return url


def gerar_id(texto):
    return hashlib.sha1(texto.encode("utf-8")).hexdigest()[:16]


PALAVRAS_VAZIAS = set(normalizar(
    "a o as os de da do das dos e em no na nos nas para por com sem um uma que se ao aos "
    "concurso concursos edital 2025 2026 2027 2028 veja confira saiba"
).split())


def tokens(titulo):
    return {t for t in normalizar(titulo).split() if len(t) > 2 and t not in PALAVRAS_VAZIAS}


def parecido(a, b):
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def para_data(valor):
    if not valor:
        return None
    try:
        return datetime.fromisoformat(valor)
    except Exception:
        return None


def ler_json(caminho, padrao):
    try:
        with open(caminho, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return padrao
    except Exception as e:
        log(f"AVISO: {caminho.name} estava corrompido ({e}); começando do zero.")
        return padrao


def salvar_json(caminho, dados):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1)
    os.replace(tmp, caminho)


# =============================================================================
#  Configuração
# =============================================================================

class ErroConfig(Exception):
    pass


def carregar_config():
    try:
        with open(ARQ_CONFIG, encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
    except FileNotFoundError:
        raise ErroConfig("O arquivo config.yaml não foi encontrado.")
    except yaml.YAMLError as e:
        linha = getattr(getattr(e, "problem_mark", None), "line", None)
        onde = f" perto da linha {linha + 1}" if linha is not None else ""
        raise ErroConfig(f"O config.yaml tem um erro de digitação{onde}. "
                         f"Confira espaços no começo da linha e aspas. Detalhe: {getattr(e, 'problem', e)}")
    if not isinstance(cfg, dict):
        raise ErroConfig("O config.yaml está vazio ou num formato inesperado.")

    for chave in ("notificacao", "orgaos", "locais", "fases", "fontes"):
        if chave not in cfg:
            raise ErroConfig(f"Está faltando a parte '{chave}:' no config.yaml.")

    loc = cfg.get("locais") or {}
    fases = cfg.get("fases") or {}
    f = {
        "minha_area": preparar_termos(cfg.get("minha_area")),
        "ignorar": preparar_termos(cfg.get("ignorar")),
        "federal_generico": preparar_termos(cfg.get("federal_generico")),
        "estadual": preparar_termos(cfg.get("estadual_ou_municipal")),
        "concurso": preparar_termos(cfg.get("palavras_concurso") or ["concurso", "edital"]),
        "bh": preparar_termos(loc.get("bh_e_regiao")),
        "perto": preparar_termos(loc.get("perto_de_bh")),
        "mg": preparar_termos(loc.get("minas_gerais")),
        "longe": preparar_termos(loc.get("longe_de_bh")),
        "outros_estados": preparar_termos(loc.get("outros_estados")),
        "nacional": preparar_termos(loc.get("nacional")),
        "fase_aberto": preparar_termos(fases.get("aberto")),
        "fase_previsto": preparar_termos(fases.get("previsto")),
        "fase_andamento": preparar_termos(fases.get("andamento")),
    }
    orgaos = []
    for i, o in enumerate(cfg.get("orgaos") or []):
        if not isinstance(o, dict) or not o.get("nome") or not o.get("termos"):
            raise ErroConfig(f"O órgão número {i + 1} da lista 'orgaos' está sem 'nome' ou sem 'termos'.")
        orgaos.append({"nome": str(o["nome"]), "termos": preparar_termos(o["termos"]),
                       "bh": sim(o.get("bh", "nao")), "nacional": sim(o.get("nacional", "nao")),
                       "grupo": sim(o.get("grupo", "nao"))})
    f["orgaos"] = orgaos

    favoritos = []
    for nome in cfg.get("favoritos") or []:
        nome = str(nome).strip()
        if nome:
            favoritos.append({"nome": nome, "norm": normalizar(nome), "termos": preparar_termos([nome])})
    f["favoritos"] = favoritos

    fontes = []
    nomes = set()
    for i, fo in enumerate(cfg.get("fontes") or []):
        if not isinstance(fo, dict) or not fo.get("nome") or not fo.get("tipo"):
            raise ErroConfig(f"A fonte número {i + 1} está sem 'nome' ou sem 'tipo'.")
        if fo["tipo"] not in ("dou", "google_news", "rss", "pagina"):
            raise ErroConfig(f"A fonte '{fo['nome']}' tem tipo '{fo['tipo']}', que não existe. "
                             "Use: dou, google_news, rss ou pagina.")
        if fo["tipo"] in ("rss", "pagina") and not fo.get("url"):
            raise ErroConfig(f"A fonte '{fo['nome']}' precisa de um 'url'.")
        if fo["tipo"] in ("dou", "google_news") and not fo.get("buscas"):
            raise ErroConfig(f"A fonte '{fo['nome']}' precisa de uma lista 'buscas'.")
        if fo["nome"] in nomes:
            raise ErroConfig(f"Tem duas fontes com o mesmo nome: '{fo['nome']}'. Mude um deles.")
        nomes.add(fo["nome"])
        if fo.get("orgao"):
            alvo = [o for o in orgaos if o["nome"] == fo["orgao"]]
            fo["_orgao"] = alvo[0] if alvo else {"nome": str(fo["orgao"]), "termos": ([], []),
                                                 "bh": True, "nacional": False}
        fontes.append(fo)
    f["fontes"] = fontes
    cfg["_f"] = f
    return cfg


# =============================================================================
#  Internet
# =============================================================================

def criar_sessao():
    s = requests.Session()
    retry = Retry(total=3, connect=3, read=3, backoff_factor=2,
                  status_forcelist=(429, 500, 502, 503, 504), allowed_methods=("GET", "POST"))
    s.mount("https://", HTTPAdapter(max_retries=retry))
    s.mount("http://", HTTPAdapter(max_retries=retry))
    s.headers.update({"User-Agent": NAVEGADOR,
                      "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.5",
                      "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"})
    return s


SESSAO = criar_sessao()


def baixar(url, inseguro=False, **kw):
    if inseguro:
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        kw["verify"] = False
    r = SESSAO.get(url, timeout=(15, 40), **kw)
    r.raise_for_status()
    return r


def explicar_erro(e):
    """Traduz o erro técnico para algo que dá para entender."""
    txt = str(e)
    m = re.search(r"too many (\d+) error responses", txt)
    if m:
        return f"o site respondeu com erro {m.group(1)} várias vezes (instável ou bloqueando acessos de fora do Brasil)"
    if isinstance(e, requests.exceptions.SSLError) or "CERTIFICATE_VERIFY_FAILED" in txt:
        return "certificado de segurança do site com problema (dá para usar 'ignorar_certificado: sim')"
    if isinstance(e, (requests.exceptions.ConnectTimeout, requests.exceptions.ConnectionError)) or "timed out" in txt:
        return "o site não respondeu (fora do ar, ou bloqueia acessos de fora do Brasil)"
    if isinstance(e, requests.exceptions.HTTPError) and e.response is not None:
        cod = e.response.status_code
        if cod in (401, 403):
            return f"o site bloqueou o acesso do monitor (erro {cod})"
        if cod == 404:
            return "esse endereço não existe mais (erro 404) — confira o url no config.yaml"
        return f"o site respondeu com erro {cod}"
    return re.sub(r"https?://\S+", "", txt)[:400]


# =============================================================================
#  Coletores: cada um devolve uma lista de itens {titulo, resumo, url, data, veiculo}
# =============================================================================

def _data_feed(entrada):
    for campo in ("published_parsed", "updated_parsed"):
        t = entrada.get(campo)
        if t:
            try:
                return datetime(*t[:6], tzinfo=timezone.utc).astimezone(FUSO).isoformat()
            except Exception:
                pass
    return None


def _ler_feed(conteudo, origem):
    feed = feedparser.parse(conteudo)
    if feed.bozo and not feed.entries:
        raise RuntimeError(f"o endereço não devolveu um feed válido ({origem})")
    itens = []
    for e in feed.entries:
        titulo = limpar_html(e.get("title", ""))
        link = e.get("link", "")
        if not titulo or not link:
            continue
        itens.append({"titulo": titulo, "resumo": limpar_html(e.get("summary", ""))[:700],
                      "url": link, "data": _data_feed(e), "veiculo": ""})
    return itens


def coletar_rss(fonte):
    r = baixar(fonte["url"], inseguro=sim(fonte.get("ignorar_certificado", "nao")))
    return _ler_feed(r.content, fonte["url"])


def coletar_google_news(fonte):
    dias = int(fonte.get("dias", 14))
    itens, vistos, erros = [], set(), []
    for busca in fonte["buscas"]:
        q = f"{busca} when:{dias}d"
        url = f"https://news.google.com/rss/search?q={quote_plus(q)}&hl=pt-BR&gl=BR&ceid=BR:pt-419"
        try:
            r = baixar(url)
            for it in _ler_feed(r.content, "Google Notícias"):
                if it["url"] in vistos:
                    continue
                vistos.add(it["url"])
                # Google Notícias coloca " - Nome do Site" no fim do título
                if " - " in it["titulo"]:
                    titulo, _, veiculo = it["titulo"].rpartition(" - ")
                    if 2 <= len(veiculo) <= 60:
                        it["titulo"], it["veiculo"] = titulo.strip(), veiculo.strip()
                it["resumo"] = ""  # o resumo do Google é só o título repetido
                itens.append(it)
        except Exception as e:
            erros.append(f"{busca[:40]}…: {explicar_erro(e)}")
        time.sleep(1)
    if erros and not itens:
        raise RuntimeError("; ".join(erros[:3]))
    if erros:
        log(f"   (algumas buscas falharam: {len(erros)})")
    return itens


def _links_uteis(elemento):
    """Quantos links "de verdade" (não apostila, rede social...) existem dentro do elemento."""
    ancoras = elemento.find_all("a", href=True, limit=12)
    if len(ancoras) >= 12:
        return 99
    n = 0
    for a in ancoras:
        t = re.sub(r"\s+", " ", a.get_text(" ")).strip()
        if len(t) >= 6 and not achar(normalizar(t), LINKS_INUTEIS):
            n += 1
    return n


def coletar_pagina(fonte):
    r = baixar(fonte["url"], inseguro=sim(fonte.get("ignorar_certificado", "nao")))
    if not r.encoding or r.encoding.lower() == "iso-8859-1":
        r.encoding = r.apparent_encoding
    sopa = BeautifulSoup(r.text, "html.parser")
    for lixo in sopa(["script", "style", "noscript", "header", "footer", "nav", "form"]):
        lixo.decompose()
    itens, vistos = [], set()
    for a in sopa.find_all("a", href=True):
        texto = re.sub(r"\s+", " ", a.get_text(" ")).strip()
        href = a["href"].strip()
        if len(texto) < 6 or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        if achar(normalizar(texto), LINKS_INUTEIS):
            continue
        link = urljoin(r.url, href)
        if not link.startswith(("http://", "https://")):
            continue
        chave = url_canonica(link)
        if chave in vistos:
            continue
        vistos.add(chave)
        # Pega o "bloco" em volta do link (para ler vagas, cidade, datas...),
        # subindo enquanto o bloco não tiver OUTRO link importante dentro.
        bloco, contexto = a, texto
        for _ in range(5):
            pai = bloco.parent
            if pai is None or pai.name in ("body", "html", "[document]"):
                break
            if _links_uteis(pai) > 1:
                break
            texto_pai = re.sub(r"\s+", " ", pai.get_text(" ")).strip()
            if len(texto_pai) > 700:
                break
            bloco, contexto = pai, texto_pai
        itens.append({"titulo": texto[:250], "resumo": contexto[:600], "url": link,
                      "data": None, "veiculo": ""})
    if not itens:
        raise RuntimeError("a página abriu, mas não tinha nenhum link (o site pode ter mudado)")
    return itens


LINKS_INUTEIS = preparar_termos(["apostila", "apostilas", "simulado", "simulados", "provas anteriores",
                                  "compartilhar", "whatsapp", "facebook", "instagram", "twitter", "youtube",
                                  "linkedin", "telegram", "cursos online", "assine", "login", "entrar"])

DOU_BUSCA = "https://www.in.gov.br/consulta/-/buscar/dou"
DOU_LINK = "https://www.in.gov.br/web/dou/-/"
DOU_CABECALHOS = {"User-Agent": "Mozilla/5.0 (compatible; monitor-concursos/1.0)",
                  "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8", "Cache-Control": "no-cache"}


def baixar_dou(url, params):
    r = requests.get(url, params=params, headers=DOU_CABECALHOS, timeout=(15, 40))
    r.raise_for_status()
    if "Request Rejected" in r.text[:600]:
        raise RuntimeError("o firewall do DOU recusou o acesso (bloqueia servidores de fora do Brasil)")
    return r


def coletar_dou(fonte):
    dias = int(fonte.get("dias", 3))
    hoje = agora()
    itens, vistos, erros = [], set(), []
    for busca in fonte["buscas"]:
        params = {"q": busca, "s": "todos", "exactDate": "personalizado", "sortType": "0",
                  "publishFrom": (hoje - timedelta(days=dias)).strftime("%d-%m-%Y"),
                  "publishTo": hoje.strftime("%d-%m-%Y")}
        try:
            for pagina in range(1, 6):  # até 5 páginas de 20 resultados por busca
                r = baixar_dou(DOU_BUSCA, params)
                sopa = BeautifulSoup(r.text, "html.parser")
                tag = sopa.find("script", id="_br_com_seatecnologia_in_buscadou_BuscaDouPortlet_params")
                if tag is None:
                    titulo_pag = (sopa.title.get_text(" ", strip=True) if sopa.title else "")[:60]
                    raise RuntimeError(f"resposta inesperada do DOU (HTTP {r.status_code}, {len(r.text)} bytes, "
                                       f"página '{titulo_pag}', endereço final {urlparse(r.url).netloc})")
                resultados = json.loads(tag.string or tag.get_text())["jsonArray"]
                for c in resultados:
                    url = DOU_LINK + c.get("urlTitle", "")
                    if url in vistos:
                        continue
                    vistos.add(url)
                    data = None
                    try:
                        data = datetime.strptime(c.get("pubDate", ""), "%d/%m/%Y").replace(tzinfo=FUSO).isoformat()
                    except Exception:
                        pass
                    hierarquia = (c.get("hierarchyStr") or "").replace("/", " / ")
                    partes = [x.strip() for x in hierarquia.split(" / ") if x.strip()]
                    orgao_txt = partes[1] if len(partes) > 1 else (partes[0] if partes else "")
                    titulo_dou = limpar_html(c.get("title", ""))
                    if orgao_txt:
                        titulo_dou = f"{orgao_txt}: {titulo_dou}"
                    itens.append({"titulo": titulo_dou,
                                  "resumo": limpar_html(c.get("content", ""))[:700],
                                  "extra": hierarquia, "url": url, "data": data,
                                  "veiculo": f"DOU {c.get('pubName', '')} · {hierarquia.split(' / ')[-1][:60]}"})
                if len(resultados) < 20 or not resultados:
                    break
                ultimo = resultados[-1]
                params.update({"id": ultimo.get("classPK"), "displayDate": ultimo.get("displayDateSortable"),
                               "newPage": pagina + 1, "currentPage": pagina})
                time.sleep(1)
        except Exception as e:
            erros.append(f"{busca[:40]}: {explicar_erro(e) if isinstance(e, requests.RequestException) else e}")
        time.sleep(1)
    if not itens and erros:
        # Plano B: lista completa das edições do dia (seção 3), filtrada depois pelo monitor
        try:
            itens = _dou_leitura_jornal(dias)
            log(f"   (busca do DOU falhou; usei a edição do dia: {len(itens)} atos)")
        except Exception as e2:
            erros.append(f"edição do dia: {explicar_erro(e2) if isinstance(e2, requests.RequestException) else e2}")
    if erros and not itens:
        raise RuntimeError("; ".join(erros[:3]))
    return itens


def _dou_leitura_jornal(dias):
    itens = []
    for d in range(min(dias, 3)):
        dia = agora() - timedelta(days=d)
        if dia.weekday() >= 5:
            continue
        r = baixar_dou("https://www.in.gov.br/leiturajornal", {"data": dia.strftime("%d-%m-%Y"), "secao": "do3"})
        sopa = BeautifulSoup(r.text, "html.parser")
        tag = sopa.find("script", id="params") or sopa.find(
            "script", id="_br_com_seatecnologia_in_buscadou_BuscaDouPortlet_params")
        if tag is None:
            raise RuntimeError(f"edição do dia sem dados (HTTP {r.status_code}, {len(r.text)} bytes)")
        for c in json.loads(tag.string or tag.get_text()).get("jsonArray", []):
            hierarquia = (c.get("hierarchyStr") or "").replace("/", " / ")
            partes = [x.strip() for x in hierarquia.split(" / ") if x.strip()]
            orgao_txt = partes[1] if len(partes) > 1 else (partes[0] if partes else "")
            titulo = limpar_html(c.get("title", ""))
            itens.append({"titulo": f"{orgao_txt}: {titulo}" if orgao_txt else titulo,
                          "resumo": limpar_html(c.get("content", ""))[:700], "extra": hierarquia,
                          "url": DOU_LINK + c.get("urlTitle", ""), "data": dia.isoformat(),
                          "veiculo": f"DOU · {orgao_txt[:60]}"})
        time.sleep(1)
    return itens


COLETORES = {"rss": coletar_rss, "google_news": coletar_google_news,
             "pagina": coletar_pagina, "dou": coletar_dou}


# =============================================================================
#  Filtro: decide se um item interessa
# =============================================================================

def _fase(texto_norm, f, ordem):
    for nome in ordem:
        if achar(texto_norm, f[f"fase_{nome}"]):
            return nome
    return None


def qual_favorito(f, nomes_orgaos, texto_norm):
    """Devolve o nome do favorito (do config.yaml) que bate com o item, ou None."""
    for fav in f["favoritos"]:
        if any(fav["norm"] in normalizar(n) for n in nomes_orgaos) or achar(texto_norm, fav["termos"]):
            return fav["nome"]
    return None


def avaliar(item, fonte, cfg):
    """Devolve (avaliação, None) se for relevante, ou (None, motivo) se não for."""
    f = cfg["_f"]
    titulo = normalizar(item["titulo"])
    corpo = normalizar(" ".join([item["titulo"], item.get("resumo", ""), item.get("extra", "")]))
    inicio = normalizar(" ".join([item["titulo"], item.get("resumo", "")[:300], item.get("extra", "")]))
    orgao_fixo = fonte.get("_orgao")

    if not orgao_fixo and not achar(corpo, f["concurso"]):
        return None, "não fala de concurso"
    t = achar(inicio, f["ignorar"])
    if t:
        return None, f"ignorado ({t})"

    orgaos = [o for o in f["orgaos"] if achar(corpo, o["termos"])]
    if orgao_fixo and all(o["nome"] != orgao_fixo["nome"] for o in orgaos):
        orgaos.insert(0, orgao_fixo)
    federal = bool(orgaos) or sim(fonte.get("federal", "nao")) or achar(corpo, f["federal_generico"])
    if not federal:
        return None, "não é federal"
    if not orgao_fixo and achar(titulo, f["estadual"]) and not any(achar(titulo, o["termos"]) for o in orgaos):
        return None, "estadual/municipal"

    # Onde é?
    org_bh = any(o["bh"] for o in orgaos)
    org_nac = any(o["nacional"] for o in orgaos)
    nacional_txt = achar(corpo, f["nacional"])
    if achar(corpo, f["bh"]):
        local = "bh"
    elif achar(corpo, f["perto"]):
        local = "perto"
    elif achar(corpo, f["longe"]):
        if nacional_txt or org_nac:
            local = "mg"
        else:
            return None, "interior de MG, longe de BH"
    elif org_bh:
        local = "bh"
    elif achar(corpo, f["mg"]):
        local = "mg"
    elif nacional_txt:
        local = "nacional"
    elif achar(corpo, f["outros_estados"]):
        return None, "outro estado"
    elif org_nac:
        local = "nacional"
    else:
        return None, "não diz o local"

    # Fase do concurso: o título manda; no resto do texto, "andamento" pesa mais
    fase = (_fase(titulo, f, ("aberto", "andamento", "previsto"))
            or _fase(corpo, f, ("andamento", "aberto", "previsto"))
            or fonte.get("fase_padrao"))

    if orgao_fixo and fase not in ("aberto", "previsto"):
        return None, "link sem cara de edital de abertura"

    area = achar(corpo, f["minha_area"])
    nome_orgao = orgaos[0]["nome"] if orgaos else "Órgão federal"
    membro = ""
    if orgaos and orgaos[0].get("grupo"):
        membro = achar(corpo, orgaos[0]["termos"]) or ""
    favorito = qual_favorito(f, [o["nome"] for o in orgaos], inicio)
    return {"orgao": nome_orgao, "orgaos": [o["nome"] for o in orgaos][:4], "local": local,
            "fase": fase, "minha_area": bool(area), "termo_area": area, "membro": membro,
            "favorito": favorito}, None


# =============================================================================
#  Notificações
# =============================================================================

def topico_ntfy(cfg):
    return (os.environ.get("NTFY_TOPICO") or str(cfg["notificacao"].get("ntfy_topico") or "")).strip()


def enviar_ntfy(cfg, titulo, mensagem, url=None, prioridade=3, tags=None, botoes=None):
    topico = topico_ntfy(cfg)
    if not topico:
        return False
    servidor = str(cfg["notificacao"].get("ntfy_servidor") or "https://ntfy.sh").rstrip("/")
    corpo = {"topic": topico, "title": titulo[:250], "message": mensagem[:3800],
             "priority": int(prioridade), "tags": tags or []}
    if url:
        corpo["click"] = url
    acoes = []
    for rotulo, link in (botoes or []):
        if link:
            acoes.append({"action": "view", "label": rotulo, "url": link, "clear": False})
    if acoes:
        corpo["actions"] = acoes[:3]
    for tentativa in range(3):
        try:
            r = requests.post(servidor + "/", data=json.dumps(corpo).encode("utf-8"),
                              headers={"Content-Type": "application/json"}, timeout=20)
            if r.status_code < 300:
                return True
            log(f"   ntfy respondeu {r.status_code}: {r.text[:200]}")
        except Exception as e:
            log(f"   ntfy falhou: {e}")
        time.sleep(3 * (tentativa + 1))
    return False


def enviar_telegram(cfg, titulo, mensagem, url=None):
    if not sim(cfg["notificacao"].get("telegram", "nao")):
        return False
    token = os.environ.get("TELEGRAM_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        log("   Telegram ligado no config, mas faltam os segredos TELEGRAM_TOKEN / TELEGRAM_CHAT_ID.")
        return False
    texto = f"<b>{html.escape(titulo)}</b>\n{html.escape(mensagem)}"
    if url:
        texto += f'\n\n<a href="{html.escape(url, quote=True)}">Abrir</a>'
    try:
        r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                          json={"chat_id": chat, "text": texto[:4000], "parse_mode": "HTML",
                                "disable_web_page_preview": True}, timeout=20)
        return r.ok
    except Exception as e:
        log(f"   Telegram falhou: {e}")
        return False


def avisar(cfg, titulo, mensagem, url=None, prioridade=3, tags=None, botoes=None, modo="normal"):
    if modo == "teste":
        log(f"   [teste, não enviado] {titulo} | {mensagem[:120]}")
        return True
    ok1 = enviar_ntfy(cfg, titulo, mensagem, url, prioridade, tags, botoes)
    ok2 = enviar_telegram(cfg, titulo, mensagem, url)
    return ok1 or ok2


def texto_item(reg):
    linhas = [reg["titulo"]]
    if reg.get("tipo_fonte") in ("dou", "pagina") and reg.get("resumo"):
        trecho = reg["resumo"]
        if trecho.startswith(reg["titulo"][:30]):
            trecho = trecho[len(reg["titulo"]):].strip(" -–:|")
        if trecho:
            linhas.append(f"“{trecho[:220]}{'…' if len(trecho) > 220 else ''}”")
    linhas.append(ROTULO_LOCAL.get(reg["local"], ""))
    if reg.get("favorito"):
        linhas.append(f"⭐ Favorito: {reg['favorito']}")
    if reg.get("minha_area"):
        linhas.append(f"🎯 Fala da sua área ({reg.get('termo_area')})")
    fonte = reg["fonte"] + (f" · {reg['veiculo']}" if reg.get("veiculo") else "")
    data = para_data(reg.get("data"))
    linhas.append(f"Fonte: {fonte}" + (f" · {data:%d/%m}" if data else ""))
    return "\n".join(l for l in linhas if l)


def notificar_item(cfg, reg, modo):
    estrela = ("⭐ " if reg.get("favorito") else "") + ("🎯 " if reg.get("minha_area") else "")
    fase = ROTULO_FASE.get(reg.get("fase"), "Novidade")
    nome = reg["orgao"]
    if reg.get("membro"):
        nome = f"{nome.split(' (')[0]} · {reg['membro'].upper()}"
    titulo = f"{estrela}{nome} — {fase}"
    if reg.get("favorito"):
        prioridade = 5 if reg.get("fase") == "aberto" else 4
        tags = ["star"]
    elif reg.get("fase") == "aberto":
        prioridade = 5 if (reg.get("minha_area") and reg["local"] == "bh") else 4
        tags = ["rotating_light"] if prioridade == 5 else ["memo"]
    else:
        prioridade, tags = 3, ["hourglass_flowing_sand"]
    painel = cfg["notificacao"].get("painel_url")
    return avisar(cfg, titulo, texto_item(reg), url=reg["url"], prioridade=prioridade, tags=tags,
                  botoes=[("Abrir", reg["url"]), ("Painel", painel)], modo=modo)


# =============================================================================
#  Execução principal
# =============================================================================

def chave_de_aviso(reg):
    if reg["orgao"] == "Órgão federal":
        return f"{gerar_id(normalizar(reg['titulo']))}|{reg['fase']}"
    if reg.get("membro"):
        return f"{reg['orgao']}|{reg['membro']}|{reg['fase']}"
    return f"{reg['orgao']}|{reg['fase']}"


def estado_inicial():
    return {"versao": VERSAO, "criado_em": agora().isoformat(), "execucoes": 0,
            "primeira_execucao_feita": False, "fontes_iniciadas": [], "vistos": {},
            "historico": [], "avisos_recentes": {}, "saude": {}, "ultimo_resumo_semanal": None,
            "semana": {"verificacoes": 0, "novidades": 0}}


def registrar_saude(estado, nome, ok, qtd=0, erro=None):
    s = estado["saude"].setdefault(nome, {"falhas_seguidas": 0, "alerta_enviado": False})
    s["ultima_tentativa"] = agora().isoformat()
    if ok:
        s.update({"ok": True, "ultimo_ok": agora().isoformat(), "itens": qtd, "erro": None})
        voltou = s["alerta_enviado"]
        s["falhas_seguidas"], s["alerta_enviado"] = 0, False
        return "voltou" if voltou else None
    s.update({"ok": False, "erro": str(erro)[:300]})
    s["falhas_seguidas"] = s.get("falhas_seguidas", 0) + 1
    if s["falhas_seguidas"] >= FALHAS_PARA_ALERTA and not s["alerta_enviado"]:
        s["alerta_enviado"] = True
        return "alertar"
    return None


def executar(modo, gatilho):
    inicio = time.time()
    cfg = carregar_config()
    f = cfg["_f"]
    estado = ler_json(ARQ_ESTADO, estado_inicial())
    for k, v in estado_inicial().items():
        estado.setdefault(k, v)

    if modo == "notificacao-teste":
        ok = avisar(cfg, "🔔 Teste do monitor de concursos",
                    "Se você está lendo isto, as notificações estão funcionando! ✅",
                    url=cfg["notificacao"].get("painel_url"), prioridade=4, tags=["white_check_mark"])
        log("Notificação de teste " + ("ENVIADA." if ok else "FALHOU (confira o tópico no config.yaml)."))
        return 0 if ok else 1

    primeira_global = not estado["primeira_execucao_feita"]
    nao_repetir = timedelta(days=int(cfg["filtros"].get("nao_repetir_por_dias", 10)))
    dias_max = timedelta(days=int(cfg["filtros"].get("dias_maximos", 21)))
    fases_outros = set(cfg["filtros"].get("avisar_nas_fases") or ["aberto"])
    fases_fav = set(cfg["filtros"].get("favoritos_avisar_nas_fases") or ["aberto", "previsto", "andamento"])
    nao_repetir_fav = timedelta(days=float(cfg["filtros"].get("favoritos_nao_repetir_por_dias", 3)))
    # Notícia só vira aviso se for recente (o Google devolve notícias antigas misturadas)
    frescor = timedelta(days=float(cfg["filtros"].get("avisar_noticias_de_ate_dias", 2)))
    chaves_na_rodada = set()
    vistos = estado["vistos"]
    historico = estado["historico"]
    candidatos, silenciosos, relatorio = [], [], []
    alertas_fonte, fontes_ok, fontes_ativas = [], 0, 0
    titulos_rodada = []

    for fonte in f["fontes"]:
        nome = fonte["nome"]
        if not sim(fonte.get("ativo", "sim")):
            estado["saude"].setdefault(nome, {})["ok"] = None
            continue
        fontes_ativas += 1
        log(f"→ {nome}")
        try:
            itens = COLETORES[fonte["tipo"]](fonte)
        except Exception as e:
            msg = explicar_erro(e)
            log(f"   ERRO: {msg}")
            if modo != "teste":
                r = registrar_saude(estado, nome, False, erro=msg)
                if r == "alertar":
                    alertas_fonte.append(("erro", nome, msg))
            relatorio.append({"fonte": nome, "ok": False, "erro": msg})
            continue
        fontes_ok += 1
        if modo != "teste":
            if registrar_saude(estado, nome, True, len(itens)) == "voltou":
                alertas_fonte.append(("voltou", nome, ""))
        primeira_fonte = nome not in estado["fontes_iniciadas"]
        silenciar = primeira_global or (primeira_fonte and not sim(fonte.get("avisar_na_primeira_vez", "nao")))
        relevantes, motivos = 0, {}

        for item in itens:
            av, motivo = avaliar(item, fonte, cfg)
            if not av:
                motivos[motivo] = motivos.get(motivo, 0) + 1
                continue
            uid = gerar_id(url_canonica(item["url"]))
            chave_titulo = gerar_id(normalizar(item["titulo"]) + av["orgao"])
            if uid in vistos or chave_titulo in vistos:
                continue
            data = para_data(item.get("data"))
            if data and agora() - data > dias_max:
                motivos["antigo"] = motivos.get("antigo", 0) + 1
                continue
            relevantes += 1
            reg = {"id": uid, "titulo": item["titulo"][:250], "resumo": item.get("resumo", "")[:300],
                   "url": item["url"], "data": item.get("data"), "encontrado_em": agora().isoformat(),
                   "fonte": nome, "tipo_fonte": fonte["tipo"], "veiculo": item.get("veiculo", ""), **av,
                   "notificado": False, "obs": ""}

            # Mesma notícia vinda de outro site?
            recentes = [h for h in historico[:150] + titulos_rodada
                        if (para_data(h.get("encontrado_em")) or agora()) > agora() - timedelta(days=30)]
            if any(parecido(reg["titulo"], h["titulo"]) >= 0.6 for h in recentes):
                vistos[uid] = vistos[chave_titulo] = agora().isoformat()
                continue
            titulos_rodada.append(reg)

            if modo != "teste":
                vistos[uid] = vistos[chave_titulo] = agora().isoformat()

            if silenciar:
                reg["obs"] = "encontrado na 1ª verificação desta fonte"
                silenciosos.append(reg)
            elif reg["fase"] not in (fases_fav if reg.get("favorito") else fases_outros):
                reg["obs"] = "fase não avisada"
            elif fonte["tipo"] in ("rss", "google_news") and data and agora() - data > frescor:
                reg["obs"] = "notícia não é de agora"
            else:
                chave_aviso = chave_de_aviso(reg)
                ultimo = para_data(estado["avisos_recentes"].get(chave_aviso))
                usa_janela = fonte["tipo"] in ("rss", "google_news")
                janela = nao_repetir_fav if reg.get("favorito") else nao_repetir
                if usa_janela and ((ultimo and agora() - ultimo < janela) or chave_aviso in chaves_na_rodada):
                    reg["obs"] = "mesmo órgão já avisado há pouco"
                else:
                    candidatos.append(reg)
                    chaves_na_rodada.add(chave_aviso)
            historico.insert(0, reg)

        log(f"   {len(itens)} itens lidos, {relevantes} relevantes novos"
            + (f" (1ª vez: sem notificar)" if silenciar and relevantes else ""))
        if modo != "teste":
            if nome not in estado["fontes_iniciadas"]:
                estado["fontes_iniciadas"].append(nome)
        relatorio.append({"fonte": nome, "ok": True, "itens": len(itens), "relevantes": relevantes,
                          "descartados": motivos})

    # ---------------- Notificações ----------------
    painel = cfg["notificacao"].get("painel_url")
    peso = {"aberto": 0, "previsto": 1}
    candidatos.sort(key=lambda r: (not r.get("favorito"), not r["minha_area"], peso.get(r["fase"], 2),
                                   {"bh": 0, "perto": 1, "mg": 2, "nacional": 3}[r["local"]]))
    maximo = int(cfg["notificacao"].get("max_por_verificacao", 6))
    enviados = 0
    for reg in candidatos[:maximo]:
        if notificar_item(cfg, reg, modo):
            reg["notificado"] = True
            enviados += 1
            estado["avisos_recentes"][chave_de_aviso(reg)] = agora().isoformat()
        time.sleep(1)
    resto = candidatos[maximo:]
    if resto:
        linhas = [f"• {r['orgao']}: {r['titulo'][:90]}" for r in resto[:12]]
        if avisar(cfg, f"📋 Mais {len(resto)} novidades de concursos", "\n".join(linhas),
                  url=painel, prioridade=3, tags=["clipboard"], modo=modo):
            for r in resto:
                r["notificado"] = True
                r["obs"] = "enviado no resumo"
                estado["avisos_recentes"][chave_de_aviso(r)] = agora().isoformat()

    if primeira_global and modo != "teste":
        destaques = [r for r in silenciosos if r["fase"] in ("aberto", "previsto")]
        destaques.sort(key=lambda r: (not r.get("favorito"), not r["minha_area"], peso.get(r["fase"], 2)))
        linhas = [f"{'⭐' if r.get('favorito') else ('🎯' if r['minha_area'] else '•')} {r['orgao']}: {r['titulo'][:80]}"
                  for r in destaques[:8]]
        msg = (f"Fontes funcionando: {fontes_ok} de {fontes_ativas}.\n"
               f"Já encontrei {len(destaques)} itens de concursos federais para BH/MG "
               f"(abertos ou previstos). Principais:\n" + ("\n".join(linhas) if linhas else "(nenhum agora)")
               + "\n\nDaqui pra frente eu só aviso o que for NOVO, 3x por dia.")
        avisar(cfg, "✅ Monitor de concursos ligado!", msg, url=painel, prioridade=4, tags=["tada"])
        for r in destaques[:8]:
            estado["avisos_recentes"][chave_de_aviso(r)] = agora().isoformat()
        estado["primeira_execucao_feita"] = True

    for tipo, nome, msg in alertas_fonte:
        if tipo == "erro":
            avisar(cfg, f"⚠️ Fonte com problema: {nome}",
                   f"Falhou {FALHAS_PARA_ALERTA} vezes seguidas. As outras fontes continuam funcionando.\n"
                   f"Erro: {msg}\n\nSe continuar por vários dias, veja a parte 'Problemas' do COMO-USAR.md.",
                   url=painel, prioridade=2, tags=["warning"], modo=modo)
        else:
            avisar(cfg, f"✅ Fonte voltou: {nome}", "Voltou a funcionar normalmente.",
                   url=painel, prioridade=2, tags=["white_check_mark"], modo=modo)

    if fontes_ativas and fontes_ok == 0:
        avisar(cfg, "❌ Nenhuma fonte respondeu",
               "Todas as fontes falharam nesta verificação. Pode ser instabilidade momentânea. "
               "Se repetir, veja a parte 'Problemas' do COMO-USAR.md.",
               url=painel, prioridade=3, tags=["x"], modo=modo)

    # ---------------- Resumo semanal ----------------
    if modo != "teste":
        estado["execucoes"] += 1
        estado["semana"]["verificacoes"] += 1
        estado["semana"]["novidades"] += enviados + len(resto)
        hoje = agora()
        ultimo_resumo = para_data(estado.get("ultimo_resumo_semanal"))
        if (sim(cfg["notificacao"].get("resumo_semanal", "sim")) and hoje.weekday() == 0
                and (not ultimo_resumo or hoje - ultimo_resumo > timedelta(days=5))
                and not primeira_global
                and agora() - (para_data(estado.get("criado_em")) or agora()) > timedelta(days=3)):
            sem = estado["semana"]
            com_problema = [n for n, s in estado["saude"].items() if s.get("ok") is False]
            msg = (f"Na última semana: {sem['verificacoes']} verificações e {sem['novidades']} novidades avisadas.\n"
                   f"Fontes OK: {fontes_ok} de {fontes_ativas}."
                   + (f"\nCom problema: {', '.join(com_problema)}" if com_problema else ""))
            avisar(cfg, "📅 Resumo semanal — monitor funcionando", msg, url=painel, prioridade=2,
                   tags=["calendar"])
            estado["ultimo_resumo_semanal"] = hoje.isoformat()
            estado["semana"] = {"verificacoes": 0, "novidades": 0}

    # ---------------- Limpeza e gravação ----------------
    limite = agora() - timedelta(days=LIMITE_VISTOS_DIAS)
    estado["vistos"] = {k: v for k, v in vistos.items() if (para_data(v) or agora()) > limite}
    estado["historico"] = historico[:LIMITE_HISTORICO]
    estado["avisos_recentes"] = {k: v for k, v in estado["avisos_recentes"].items()
                                 if (para_data(v) or agora()) > agora() - timedelta(days=60)}
    estado["ultima_execucao"] = {"quando": agora().isoformat(), "gatilho": gatilho, "modo": modo,
                                 "fontes_ok": fontes_ok, "fontes_ativas": fontes_ativas,
                                 "notificados": enviados + len(resto), "duracao_s": round(time.time() - inicio)}

    if modo == "teste":
        salvar_json(ARQ_TESTE, {"quando": agora().isoformat(), "relatorio": relatorio,
                                "seriam_avisados": [{k: r.get(k) for k in ("orgao", "membro", "favorito", "fase", "local",
                                                                             "titulo", "data", "fonte")} for r in candidatos],
                                "encontrados": titulos_rodada[:200]})
        log(f"\nMODO TESTE: nada foi notificado nem salvo. {len(titulos_rodada)} itens relevantes novos.")
        for r in titulos_rodada[:60]:
            log(f"  [{r['fase'] or '-'}|{r['local']}{'|⭐' if r.get('favorito') else ''}{'|🎯' if r['minha_area'] else ''}] "
                f"{r['orgao']}: {r['titulo'][:100]}")
        return 0

    for h in estado["historico"]:
        h["favorito"] = qual_favorito(f, [h.get("orgao", "")], normalizar(h.get("titulo", "")))
    salvar_json(ARQ_ESTADO, estado)
    gerar_painel(cfg, estado)
    atualizar_readme(cfg, estado)
    log(f"\nFim: {fontes_ok}/{fontes_ativas} fontes OK, {enviados + len(resto)} notificações, "
        f"{round(time.time() - inicio)}s.")
    return 0


# =============================================================================
#  Painel e README
# =============================================================================

def gerar_painel(cfg, estado):
    fontes = []
    for fo in cfg["_f"]["fontes"]:
        s = estado["saude"].get(fo["nome"], {})
        status = "pausada" if not sim(fo.get("ativo", "sim")) else ("ok" if s.get("ok") else
                                                                     ("erro" if s.get("ok") is False else "nova"))
        fontes.append({"nome": fo["nome"], "tipo": fo["tipo"], "status": status,
                       "ultimo_ok": s.get("ultimo_ok"), "erro": s.get("erro"), "itens": s.get("itens"),
                       "falhas_seguidas": s.get("falhas_seguidas", 0)})
    campos = ("id", "titulo", "resumo", "url", "data", "encontrado_em", "fonte", "veiculo", "orgao",
              "local", "fase", "minha_area", "favorito", "notificado", "obs")
    salvar_json(ARQ_PAINEL, {
        "versao": VERSAO, "gerado_em": agora().isoformat(), "execucoes": estado["execucoes"],
        "ultima_execucao": estado.get("ultima_execucao"), "fontes": fontes,
        "itens": [{k: h.get(k) for k in campos} for h in estado["historico"][:300]],
    })


def _md(texto):
    return re.sub(r"([|\[\]<>*_`])", r"\\\1", str(texto or ""))


def atualizar_readme(cfg, estado):
    try:
        conteudo = ARQ_README.read_text(encoding="utf-8")
    except FileNotFoundError:
        return
    ini, fim = "<!-- LISTA:INICIO -->", "<!-- LISTA:FIM -->"
    if ini not in conteudo or fim not in conteudo:
        return
    ue = estado.get("ultima_execucao") or {}
    quando = para_data(ue.get("quando"))
    linhas = [f"**Última verificação:** {quando:%d/%m/%Y às %H:%M} · "
              f"fontes OK: {ue.get('fontes_ok')}/{ue.get('fontes_ativas')}" if quando else "", "",
              "_Favoritos primeiro, depois abertos e previstos; BH antes do resto; até 2 notícias por órgão. "
              "Lista completa no painel._", "",
              "| | Órgão | Notícia | Local | Achado em |", "|---|---|---|---|---|"]
    ordem_local = {"bh": 0, "perto": 1, "mg": 2, "nacional": 3}
    candidatos = [h for h in estado["historico"] if h.get("fase") in ("aberto", "previsto")]
    candidatos.sort(key=lambda h: (not h.get("favorito"), h["fase"] != "aberto",
                                   ordem_local.get(h.get("local"), 4), not h.get("minha_area")))
    itens, por_orgao = [], {}
    for h in candidatos:  # no máximo 2 notícias por órgão, para a lista não ficar repetitiva
        chave = h.get("orgao", "") + "|" + (h.get("membro") or "")
        if por_orgao.get(chave, 0) >= 2:
            continue
        por_orgao[chave] = por_orgao.get(chave, 0) + 1
        itens.append(h)
        if len(itens) >= 30:
            break
    for h in itens:
        icone = "🟢" if h["fase"] == "aberto" else "🟡"
        estrela = ("⭐ " if h.get("favorito") else "") + ("🎯 " if h.get("minha_area") else "")
        url = h["url"] if str(h["url"]).startswith(("http://", "https://")) else ""
        d = para_data(h.get("encontrado_em"))
        linhas.append(f"| {icone} | {estrela}{_md(h['orgao'])} | [{_md(h['titulo'][:110])}]({url}) | "
                      f"{_md(ROTULO_LOCAL.get(h['local'], ''))} | {d:%d/%m} |" if d else "")
    if not itens:
        linhas.append("| | — | Nada encontrado ainda | | |")
    linhas += ["", "🟢 edital/inscrições · 🟡 previsto/autorizado · ⭐ favorito · 🎯 sua área"]
    novo = conteudo.split(ini)[0] + ini + "\n" + "\n".join(linhas) + "\n" + fim + conteudo.split(fim, 1)[1]
    ARQ_README.write_text(novo, encoding="utf-8")


# =============================================================================

def marcar_que_avisou_erro():
    try:
        Path(os.environ.get("RUNNER_TEMP", "/tmp"), "monitor_avisou_erro").write_text("1")
    except Exception:
        pass


def main():
    p = argparse.ArgumentParser(description="Monitor de concursos federais (BH e região)")
    p.add_argument("--modo", default="normal", choices=["normal", "teste", "notificacao-teste"])
    p.add_argument("--gatilho", default="manual")
    a = p.parse_args()

    modo = a.modo
    # Mudanças no código com "[teste]" na mensagem rodam sem notificar (uso do desenvolvedor)
    if a.gatilho == "push" and "[teste]" in os.environ.get("MENSAGEM_COMMIT", ""):
        modo = "teste"
    log(f"Monitor de concursos v{VERSAO} — modo: {modo}, gatilho: {a.gatilho}")
    try:
        sys.exit(executar(modo, a.gatilho))
    except ErroConfig as e:
        log(f"ERRO DE CONFIGURAÇÃO: {e}")
        try:
            cfg_min = yaml.safe_load(open(ARQ_CONFIG, encoding="utf-8"))
        except Exception:
            cfg_min = None
        topico = os.environ.get("NTFY_TOPICO") or (cfg_min or {}).get("notificacao", {}).get("ntfy_topico")
        if topico and modo != "teste":
            requests.post("https://ntfy.sh/", timeout=20, data=json.dumps({
                "topic": topico, "title": "⚠️ Erro no config.yaml do monitor",
                "message": f"{e}\n\nO monitor não rodou. Corrija o arquivo ou volte para a versão anterior "
                           f"(no GitHub: config.yaml → History).", "priority": 4, "tags": ["warning"]}).encode())
            marcar_que_avisou_erro()
        sys.exit(2)
    except Exception as e:
        log("ERRO INESPERADO:\n" + traceback.format_exc())
        try:
            cfg_min = yaml.safe_load(open(ARQ_CONFIG, encoding="utf-8")) or {}
            topico = os.environ.get("NTFY_TOPICO") or cfg_min.get("notificacao", {}).get("ntfy_topico")
            if topico and modo != "teste":
                requests.post("https://ntfy.sh/", timeout=20, data=json.dumps({
                    "topic": topico, "title": "❌ O monitor de concursos deu erro",
                    "message": f"{type(e).__name__}: {str(e)[:300]}\n\nNa próxima verificação ele tenta de novo. "
                               "Se repetir, veja 'Problemas' no COMO-USAR.md.",
                    "priority": 3, "tags": ["x"]}).encode())
                marcar_que_avisou_erro()
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()
