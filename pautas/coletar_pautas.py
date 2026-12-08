#!/usr/bin/env python3
"""Coleta única das pautas da Câmara e do Senado (camada L1, sem tokens).

Saídas em pautas/:
  semana_camara.json / semana_senado.json  -> bruto (não leia nos agentes)
  filtrado.json                            -> só itens que casam com termos.txt + eventos de comissões
  status.json                              -> estado por fonte (ok/erro). Se != ok, o agente deve cair para a web.
Nada é inventado: URLs só são montadas a partir de ids devolvidos pela API.
"""
import json, re, sys, datetime as dt, urllib.request, urllib.parse, urllib.error, time, pathlib

OUT = pathlib.Path(__file__).parent
HOJE = dt.date.today()
INI = HOJE - dt.timedelta(days=HOJE.weekday())          # segunda da semana corrente
FIM = INI + dt.timedelta(days=11)                       # até a sexta da semana seguinte
UA = {"User-Agent": "concordia-pautas/1.0", "Accept": "application/json"}

def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
            time.sleep(2 * (i + 1))
    raise RuntimeError(err)

# ---------- termos ----------
def carregar_termos():
    t = []
    for l in open(OUT / "termos.txt", encoding="utf-8"):
        l = l.strip()
        if l and not l.startswith("#"):
            t.append([p.strip() for p in l.split("&&") if p.strip()])
    return t

def cs(p):  # siglas curtas respeitam caixa
    return (p.isupper() and len(p) <= 6) or p in ("Tipi", "CEG-MS")

def tem(texto, p):
    pat = re.escape(p)
    if len(p) <= 6 or (p.isalpha() and len(p) <= 5):
        pat = r"(?<!\w)" + pat + r"(?!\w)"
    return re.search(pat, texto, 0 if cs(p) else re.I) is not None

def casa_termos(texto, termos):
    achados = []
    for partes in termos:
        if partes and partes[-1].lower().startswith("seção 2"):
            continue  # termo exclusivo do DOU
        if all(tem(texto, p) for p in partes):
            achados.append(" && ".join(partes))
    return achados

# ---------- Câmara ----------
def camara():
    base = "https://dadosabertos.camara.leg.br/api/v2"
    eventos, pag = [], 1
    while True:
        q = urllib.parse.urlencode({"dataInicio": INI.isoformat(), "dataFim": FIM.isoformat(),
                                    "ordem": "ASC", "ordenarPor": "dataHoraInicio", "itens": 100, "pagina": pag})
        d = get(f"{base}/eventos?{q}")
        eventos += d.get("dados", [])
        if not any(l.get("rel") == "next" for l in d.get("links", [])):
            break
        pag += 1
    saida = []
    for e in eventos:
        if "cancel" in (e.get("situacao") or "").lower():
            continue
        try:
            pauta = get(f"{base}/eventos/{e['id']}/pauta").get("dados", [])
        except Exception as ex:
            pauta = []
            e["_erro_pauta"] = str(ex)
        itens = []
        for p in pauta:
            pr = p.get("proposicaoRelacionada_") or p.get("proposicaoRelacionada") or {}
            itens.append({
                "ordem": p.get("ordem"), "regime": p.get("regime"), "situacao": p.get("situacaoItem"),
                "titulo": p.get("titulo"), "topico": p.get("topico"),
                "proposicao": (f"{pr.get('siglaTipo','')} {pr.get('numero','')}/{pr.get('ano','')}".strip() if pr else None),
                "ementa": pr.get("ementa") if pr else None,
                "url_ficha": (f"https://www.camara.leg.br/proposicoesWeb/fichadetramitacao?idProposicao={pr['id']}" if pr.get("id") else None),
            })
        saida.append({
            "id": e["id"], "inicio": e.get("dataHoraInicio"), "fim": e.get("dataHoraFim"),
            "tipo": e.get("descricaoTipo"), "situacao": e.get("situacao"), "descricao": e.get("descricao"),
            "orgaos": [{"sigla": o.get("sigla"), "nome": o.get("nome")} for o in e.get("orgaos", [])],
            "local": (e.get("localCamara") or {}).get("nome"),
            "url_evento": f"https://www.camara.leg.br/evento-legislativo/{e['id']}",
            "itens": itens,
        })
    return saida

# ---------- Senado ----------
def senado():
    """Endpoint do Senado a validar na primeira execução; falha vira status=erro, sem inventar nada."""
    base = "https://legis.senado.leg.br/dadosabertos"
    d = get(f"{base}/agenda/{INI.strftime('%Y%m%d')}/{FIM.strftime('%Y%m%d')}/detalhe")
    def achar(o):
        if isinstance(o, dict):
            if "Reuniao" in o or "reunioes" in o:
                return o.get("Reuniao") or o.get("reunioes")
            for v in o.values():
                r = achar(v)
                if r is not None:
                    return r
        elif isinstance(o, list):
            for v in o:
                r = achar(v)
                if r is not None:
                    return r
        return None
    r = achar(d)
    return r if isinstance(r, list) else ([r] if r else d)

def texto_evento(e):
    partes = [e.get("descricao") or "", e.get("tipo") or "", " ".join(o.get("sigla") or "" for o in e.get("orgaos", []))]
    for i in e.get("itens", []):
        partes += [i.get("titulo") or "", i.get("topico") or "", i.get("ementa") or "", i.get("proposicao") or ""]
    return " ".join(partes)

def main():
    termos = carregar_termos()
    status = {"gerado_em": dt.datetime.utcnow().isoformat() + "Z", "janela": [INI.isoformat(), FIM.isoformat()], "fontes": {}}
    filtrado = {"janela": status["janela"], "camara": [], "senado_bruto_filtrado": []}
    try:
        cam = camara()
        (OUT / "semana_camara.json").write_text(json.dumps(cam, ensure_ascii=False), encoding="utf-8")
        for e in cam:
            hits = casa_termos(texto_evento(e), termos)
            itens_hit = [dict(i, termos=casa_termos(" ".join(str(i.get(k) or "") for k in ("titulo", "topico", "ementa", "proposicao")), termos)) for i in e["itens"]]
            itens_hit = [i for i in itens_hit if i["termos"]]
            if itens_hit or hits:
                filtrado["camara"].append({k: e[k] for k in ("id", "inicio", "tipo", "situacao", "descricao", "orgaos", "local", "url_evento")} | {"termos_evento": hits, "itens_com_termo": itens_hit, "n_itens_total": len(e["itens"])})
        status["fontes"]["camara"] = {"status": "ok", "eventos": len(cam)}
    except Exception as ex:
        status["fontes"]["camara"] = {"status": "erro", "erro": str(ex)}
    try:
        sen = senado()
        (OUT / "semana_senado.json").write_text(json.dumps(sen, ensure_ascii=False), encoding="utf-8")
        lista = sen if isinstance(sen, list) else [sen]
        for r in lista:
            if casa_termos(json.dumps(r, ensure_ascii=False), termos):
                filtrado["senado_bruto_filtrado"].append(r)
        status["fontes"]["senado"] = {"status": "ok", "reunioes": len(lista)}
    except Exception as ex:
        status["fontes"]["senado"] = {"status": "erro", "erro": str(ex)}
    (OUT / "filtrado.json").write_text(json.dumps(filtrado, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(status, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
