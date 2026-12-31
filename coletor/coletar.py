#!/usr/bin/env python3
"""Coleta, no Diário Oficial da Cidade de São Paulo, os deferimentos de Licença de
Funcionamento do Empreenda Fácil da Subprefeitura do Itaim Paulista.

Uso:
  coletar.py                                  coleta diária (dias novos + revisão dos últimos dias)
  coletar.py --de 2026-07-01 --ate 2026-12-31 coleta um intervalo
  coletar.py --sondar 2026-12-30              só mostra o que o portal responde, sem gravar

Só usa a biblioteca padrão do Python. Os diários não são guardados, apenas os deferimentos.
"""
import argparse
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

BASE = "https://diariooficial.prefeitura.sp.gov.br/md_epubli_controlador.php?acao=edicao_consultar"
AGENTE = "diario-licencas-coletor/1.0"
ORGAO = "itaim paulista"
DADOS = Path(__file__).resolve().parent.parent / "dados"
FUSO = timezone(timedelta(hours=-3))  # São Paulo, sem horário de verão
INICIO = date(2026, 7, 1)  # começo do histórico
DIAS_REVISAO = 5   # edições extras podem sair depois da primeira coleta
PAUSA = 1.0        # segundos entre requisições, para não pesar no portal


class ErroColeta(Exception):
    pass


def requisitar(url, dados=None, tentativas=3):
    corpo = urllib.parse.urlencode(dados).encode() if dados else None
    for n in range(1, tentativas + 1):
        try:
            req = urllib.request.Request(url, data=corpo, headers={"User-Agent": AGENTE, "Accept": "text/html"})
            with urllib.request.urlopen(req, timeout=180) as r:
                bruto = r.read()
            try:
                return bruto.decode("utf-8")
            except UnicodeDecodeError:
                return bruto.decode("cp1252", errors="replace")
        except urllib.error.HTTPError as e:
            # Recusa (403 etc.) não melhora insistindo.
            if 400 <= e.code < 500 and e.code != 429:
                raise ErroColeta(f"o portal recusou o acesso (HTTP {e.code})") from e
            erro = e
        except (OSError, TimeoutError) as e:
            erro = e
        if n < tentativas:
            time.sleep(10 * n)
    raise ErroColeta(f"o portal não respondeu: {erro}")


def limpar(trecho):
    texto = re.sub(r"<[^>]+>", " ", trecho)
    return " ".join(html.unescape(texto).split())


def ler_edicoes(pagina):
    """[(id, nome, selecionada)] das edições do dia; lista vazia se não houve edição."""
    bloco = re.search(r'<select[^>]*id="selectEdicoes".*?</select>', pagina, re.S)
    if not bloco:
        return []
    return [(i, limpar(nome), "selected" in attrs)
            for i, attrs, nome in re.findall(r'<option value="(\d+)"([^>]*)>(.*?)</option>', bloco.group(0), re.S)]


RX_MARCAS = re.compile(
    r'<h2[^>]*class="orgao"[^>]*>(?P<orgao>.*?)</h2>'
    r'|<h3[^>]*class="unidade"[^>]*>(?P<unidade>.*?)</h3>'
    r'|<article[^>]*class="publicacao"[^>]*>(?P<pub>.*?)</article>', re.S)
RX_DOCUMENTO = re.compile(r'Documento:\s*<a[^>]*href="([^"]+)"[^>]*>\s*(\d+)', re.S)
RX_PROCESSO = re.compile(r"\b\d{4}\.\d{4}/\d{7}-\d\b")
# Desde julho de 2026 o CNPJ pode ter letras.
RX_EMPRESA = re.compile(r"\bA empresa (.+?) CNPJ:? ([0-9A-Z./-]{8,18}) teve sua licença deferida", re.I)


def cnpj_valido(c):
    if len(c) != 14 or not c[12:].isdigit():
        return False
    for fim in (12, 13):
        soma = sum((ord(x) - 48) * (2 + (fim - 1 - i) % 8) for i, x in enumerate(c[:fim]))
        if int(c[fim]) != (0 if soma % 11 < 2 else 11 - soma % 11):
            return False
    return True


def arrumar_cnpj(publicado):
    """Tira a pontuação e repõe os zeros iniciais que o Diário às vezes omite."""
    c = re.sub(r"[./-]", "", publicado).upper()
    completo = c.zfill(14)
    return completo if cnpj_valido(completo) else c


def extrair(pagina):
    """Devolve (total de publicações da página, deferimentos encontrados)."""
    orgao, total, achados = "", 0, []
    for m in RX_MARCAS.finditer(pagina):
        if m["orgao"] is not None:
            orgao = limpar(m["orgao"])
            continue
        if m["pub"] is None:
            continue
        total += 1
        if ORGAO not in orgao.lower():
            continue
        texto = limpar(m["pub"])
        if "empreenda fácil" not in texto.lower() or not re.search(r"\bDEFERIDO\b", texto):
            continue
        doc = RX_DOCUMENTO.search(m["pub"])
        proc = RX_PROCESSO.search(texto)
        emp = RX_EMPRESA.search(texto)
        reg = {
            "processo": proc.group(0) if proc else None,
            "empresa": emp.group(1).strip() if emp else None,
            "cnpj": arrumar_cnpj(emp.group(2)) if emp else None,
            "documento": doc.group(2) if doc else None,
            "url": html.unescape(doc.group(1)) if doc else None,
        }
        if not all(reg.values()):
            reg["texto"] = texto  # fora do padrão: guarda o texto para não perder a publicação
        achados.append(reg)
    return total, achados


def coletar_dia(dia):
    dta = dia.strftime("%d/%m/%Y")
    primeira = requisitar(f"{BASE}&dta={urllib.parse.quote(dta, safe='')}")
    edicoes = ler_edicoes(primeira)
    if not edicoes:
        # Só aceita "dia sem Diário" se o portal disser isso; senão, o site pode ter mudado.
        if f"Sem publicações no dia {dta}" in limpar(primeira):
            return {"edicoes": 0, "publicacoes": 0, "registros": []}
        # Com uma única edição no dia, a página não traz o seletor de edições.
        if not RX_MARCAS.search(primeira):
            raise ErroColeta(f"{dta}: página em formato inesperado ({len(primeira)} caracteres)")
    paginas = [primeira]
    for id_edicao, _, selecionada in edicoes:
        if not selecionada:
            time.sleep(PAUSA)
            paginas.append(requisitar(BASE, {"hdnDtaEdicao": dta, "hdnTipoEdicao": "C",
                                             "hdnBolEdicaoGerada": "false", "hdnIdEdicao": id_edicao}))
    total, registros = 0, {}
    for p in paginas:
        n, achados = extrair(p)
        total += n
        for r in achados:
            registros[r["documento"] or r["processo"] or r["texto"]] = r
    if total == 0:
        raise ErroColeta(f"{dta}: há edição, mas nenhuma publicação foi lida; o site pode ter mudado")
    return {"edicoes": len(paginas), "publicacoes": total,
            "registros": sorted(registros.values(), key=lambda r: (r["processo"] or "", r["documento"] or ""))}


def caminho_mes(dia):
    return DADOS / f"{dia:%Y-%m}.json"


def ler_json(caminho, padrao):
    return json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else padrao


def gravar_json(caminho, obj):
    caminho.parent.mkdir(exist_ok=True)
    caminho.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def dias_coletados():
    return {d: v for arq in sorted(DADOS.glob("????-??.json")) for d, v in ler_json(arq, {}).items()}


def gravar_dia(dia, resultado):
    mes = ler_json(caminho_mes(dia), {})
    mes[dia.isoformat()] = resultado
    gravar_json(caminho_mes(dia), dict(sorted(mes.items())))


def gravar_indice():
    dias = dias_coletados()
    com_edicao = [d for d, v in dias.items() if v["edicoes"]]
    gravar_json(DADOS / "indice.json", {
        "atualizado_em": datetime.now(FUSO).isoformat(timespec="minutes"),
        "primeiro_dia": min(dias, default=None),
        "ultimo_dia": max(dias, default=None),
        "ultima_edicao": max(com_edicao, default=None),
        "meses": sorted({d[:7] for d in dias}),
    })


def sondar(dia):
    pagina = requisitar(f"{BASE}&dta={urllib.parse.quote(dia.strftime('%d/%m/%Y'), safe='')}")
    print(f"{dia}: {len(pagina)} caracteres, edições={ler_edicoes(pagina)}, publicações={extrair(pagina)[0]}, "
          f"diarioaberto={'diarioaberto' in pagina}, select={'selectEdicoes' in pagina}")
    texto = limpar(re.sub(r"<(script|style|select).*?</\1>", " ", pagina, flags=re.S))
    print("   trechos:", [texto[max(0, m.start() - 60):m.end() + 60] for m in re.finditer(r"(?i)edi[çc][ãa]o|publica[çc]", texto)][:8])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--de", type=date.fromisoformat)
    ap.add_argument("--ate", type=date.fromisoformat)
    ap.add_argument("--sondar", type=date.fromisoformat, nargs="+")
    a = ap.parse_args()
    if a.sondar:
        for d in a.sondar:
            sondar(d)
            time.sleep(PAUSA)
        return 0

    hoje = datetime.now(FUSO).date()
    fim = min(a.ate or hoje, hoje)
    if a.de:
        dias = [a.de + timedelta(days=n) for n in range((fim - a.de).days + 1)]
    else:
        # Revê os últimos dias e preenche qualquer dia que tenha faltado por falha anterior.
        feitos = dias_coletados()
        revisao = hoje - timedelta(days=DIAS_REVISAO)
        todos = [INICIO + timedelta(days=n) for n in range((fim - INICIO).days + 1)]
        dias = [d for d in todos if d >= revisao or d.isoformat() not in feitos]
    falhas = []
    for dia in dias:
        try:
            r = coletar_dia(dia)
            gravar_dia(dia, r)
            fora = sum("texto" in x for x in r["registros"])
            print(f"{dia}: {r['edicoes']} edição(ões), {r['publicacoes']} publicações, "
                  f"{len(r['registros'])} deferimento(s)" + (f", {fora} FORA DO PADRÃO" if fora else ""), flush=True)
        except ErroColeta as e:
            falhas.append(dia)
            print(f"{dia}: FALHA - {e}", file=sys.stderr, flush=True)
            if "recusou" in str(e):
                break
        time.sleep(PAUSA)
    gravar_indice()
    # Falha visível: o GitHub avisa por e-mail quando a execução termina com erro.
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
