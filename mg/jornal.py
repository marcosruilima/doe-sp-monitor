"""Coleta o Diário do Executivo de Minas Gerais (Jornal Minas Gerais) via a API do próprio portal.
- Autentica como visitante público (POST vazio em Autenticacao/Autenticar), como faz o site.
- O servidor do portal envia o certificado intermediário errado; aqui baixamos o intermediário correto
  (endereço AIA publicado no certificado do site), conferimos que ele fecha a cadeia até uma raiz
  confiável e só então o usamos. A verificação de certificado permanece ligada.
- Desde 29/12/2026 o portal usa o novo sistema (API v1 "Edicao/..."). O PDF do caderno vem de
  GET Edicao/ObterPdfCadernoEdicao/<idCaderno>; o antigo Jornal/ObterEdicaoPorId/<id> devolve, para os
  IDs novos, edições de 2018, por isso só é usado como alternativa para edições antigas (IDs do
  sistema anterior) e sempre com validação da data impressa no PDF.
- Antes de salvar .pdf (capturado pelo runner), .txt e _sumario.json, a data impressa no cabeçalho
  das primeiras páginas do PDF é comparada com a data esperada da edição. Se divergir (ou não for
  encontrada), o arquivo é rejeitado, nada é salvo e o script termina com código 1.
"""
import base64, glob, json, os, re, shutil, ssl, subprocess, sys, tempfile, unicodedata, urllib.error, urllib.request
from datetime import datetime, timezone, timedelta

H = "www.jornalminasgerais.mg.gov.br"
BASE = f"https://{H}/api/v1/"
SAIDA = "mg/jornal"
INTER = "mg/certs/intermediario_jornal_mg.pem"
DIAS = int(os.environ.get("DIAS", "10"))
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
PAGINAS_CABECALHO = 3

def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, **kw)

def garantir_intermediario():
    folha = ssl.get_server_certificate((H, 443))  # apenas lê o certificado público do servidor
    tmp = tempfile.mkdtemp()
    fpem = os.path.join(tmp, "folha.pem"); open(fpem, "w").write(folha)
    txt = sh(["openssl", "x509", "-in", fpem, "-noout", "-text"]).stdout
    m = re.search(r"CA Issuers - URI:(\S+)", txt)
    if not m:
        raise SystemExit("AIA do certificado não encontrado")
    url = m.group(1)
    dados = urllib.request.urlopen(url, timeout=30).read()
    try:
        inter_pem = ssl.DER_cert_to_PEM_cert(dados)
    except Exception:
        inter_pem = dados.decode()
    ipem = os.path.join(tmp, "inter.pem"); open(ipem, "w").write(inter_pem)
    v = sh(["openssl", "verify", "-untrusted", ipem, fpem])
    print("openssl verify:", (v.stdout + v.stderr).strip())
    if "OK" not in v.stdout:
        raise SystemExit("O intermediário baixado não fecha a cadeia até uma raiz confiável; abortando")
    os.makedirs(os.path.dirname(INTER), exist_ok=True)
    shutil.copy(ipem, INTER)
    print("Intermediário gravado em", INTER, "origem", url)

if not os.path.exists(INTER):
    garantir_intermediario()
ctx = ssl.create_default_context()
ctx.load_verify_locations(INTER)

class ErroHTTP(Exception):
    def __init__(self, codigo, corpo):
        super().__init__(f"HTTP {codigo}: {corpo[:200]!r}")
        self.codigo = codigo

def chamar(caminho, metodo="GET", token=None, corpo=None, bruto=False):
    """Chama a API. bruto=True devolve (bytes, headers); senão devolve o JSON decodificado."""
    h = {"User-Agent": UA, "Accept": "*/*" if bruto else "application/json"}
    if token: h["Authorization"] = f"Bearer {token}"
    dados = None
    if metodo == "POST":
        h["Content-Type"] = "application/json"; dados = json.dumps(corpo if corpo is not None else {}).encode()
    req = urllib.request.Request(BASE + caminho, data=dados, headers=h, method=metodo)
    import time
    for tentativa in range(1, 4):  # o portal às vezes derruba a conexão TLS; tenta de novo
        try:
            with urllib.request.urlopen(req, timeout=600, context=ctx) as r:
                b = r.read()
                return (b, dict(r.headers)) if bruto else json.loads(b)
        except urllib.error.HTTPError as ex:
            raise ErroHTTP(ex.code, ex.read()) from None
        except (urllib.error.URLError, ssl.SSLError, ConnectionError, TimeoutError) as ex:
            if tentativa == 3:
                raise
            print(f"aviso: falha de conexão em {caminho} (tentativa {tentativa}): {ex!r}; repetindo")
            time.sleep(10 * tentativa)

# ---------------------------------------------------------------- validação de data
MESES = {"janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7,
         "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}
DIA_SEMANA = r"(?:segunda|terca|quarta|quinta|sexta|sabado|domingo)(?:-feira)?"
# Cabeçalho novo (a partir de 29/12/2026): "Belo Horizonte, quarta-feira, 30 de dezembro de 2026 | Ano 134 - Nº 250"
#   ou, nas páginas internas, "Belo Horizonte, quarta-feira" / "30 de dezembro de 2026 - Ano 134 - Nº 250".
# Cabeçalho antigo: "BELO HORIZONTE, SEGUNDA-FEIRA, 28 DE Dezembro DE 2026".
RE_CAB = re.compile(r"belo horizonte,\s*" + DIA_SEMANA + r"\s*,?\s*(\d{1,2})\s+de\s+([a-z]+)\s+de\s+(\d{4})")

def _sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").lower()

def datas_cabecalho(pdff, paginas=PAGINAS_CABECALHO):
    """Datas impressas no cabeçalho das primeiras páginas do PDF (lista de 'AAAA-MM-DD', na ordem)."""
    import pymupdf
    achadas = []
    with pymupdf.open(pdff) as doc:
        for i in range(min(paginas, doc.page_count)):
            t = _sem_acento(doc[i].get_text())
            t = re.sub(r"\s+", " ", t)
            for d, mes, a in RE_CAB.findall(t):
                if mes in MESES:
                    achadas.append(f"{int(a):04d}-{MESES[mes]:02d}-{int(d):02d}")
    return achadas

def validar_data(pdff, esperada):
    """Devolve (ok, datas_encontradas, motivo)."""
    try:
        achadas = datas_cabecalho(pdff)
    except Exception as ex:
        return False, [], f"não foi possível ler o PDF para conferir a data: {ex!r}"
    if not achadas:
        return False, achadas, "data não encontrada no cabeçalho das primeiras páginas do PDF"
    divergentes = sorted({d for d in achadas if d != esperada})
    if divergentes:
        return False, achadas, f"data impressa no PDF {divergentes} difere da data esperada {esperada}"
    return True, achadas, ""

def paginas_pdf(pdff):
    try:
        import pymupdf
        with pymupdf.open(pdff) as doc:
            return doc.page_count
    except Exception:
        return None

# ---------------------------------------------------------------- descoberta de edições
def meses_entre(ini, fim):
    a, m = ini.year, ini.month
    while (a, m) <= (fim.year, fim.month):
        yield a, m
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)

def listar_calendario(tok, corte, hoje):
    eds = []
    for a, m in meses_entre(corte, hoje):
        r = chamar(f"Edicao/ObterCalendarioEdicoes?Ano={a}&Mes={m}", token=tok)
        for e in r.get("dados") or []:
            eds.append({"data": e["dataPublicacao"][:10], "id_calendario": e["edicaoId"],
                        "extra": bool(e.get("edicaoExtra"))})
    return eds

def edicoes_da_data(tok, data):
    """Edições do novo sistema publicadas na data (lista; vazia se a data é do sistema antigo)."""
    try:
        r = chamar(f"Edicao/ObterEdicoesPorDataPublicacao?dataPublicacao={data}", token=tok)
    except ErroHTTP as ex:
        if ex.codigo in (400, 404):
            return []
        raise
    return r.get("dados") or []

def caderno_executivo(edicao):
    cads = edicao.get("cadernosPublicados") or []
    for c in cads:
        if c.get("tipoCaderno") == 1 or "executivo" in (c.get("nome") or "").lower():
            return c
    return None

def baixar_novo(tok, id_caderno, pdff):
    b, h = chamar(f"Edicao/ObterPdfCadernoEdicao/{id_caderno}", token=tok, bruto=True)
    if not b.startswith(b"%PDF"):
        raise RuntimeError(f"resposta de ObterPdfCadernoEdicao/{id_caderno} não é PDF: {b[:120]!r}")
    open(pdff, "wb").write(b)
    return len(b), h.get("Content-Disposition")

def baixar_antigo(tok, id_caderno, pdff):
    r = chamar(f"Jornal/ObterEdicaoPorId/{id_caderno}?pagina=1", token=tok)["dados"]
    pdfb = base64.b64decode(r["arquivoCadernoPrincipal"]["arquivo"])
    open(pdff, "wb").write(pdfb)
    return len(pdfb), r

def ja_salvo(data, id_caderno, extra):
    if os.path.exists(os.path.join(SAIDA, f"{data}_id{id_caderno}_executivo.txt")):
        return True
    # Edição extra: só é pulada se já houver arquivo dessa data marcado como extra.
    # Outro arquivo da mesma data só conta se for do mesmo tipo (ordinária x extra).
    for s in glob.glob(os.path.join(SAIDA, f"{data}_id*_sumario.json")):
        try:
            if bool(json.load(open(s)).get("extra")) == bool(extra):
                return True
        except Exception:
            pass
    if not extra and not glob.glob(os.path.join(SAIDA, f"{data}_id*_sumario.json")): 
        return bool(glob.glob(os.path.join(SAIDA, f"{data}_id*_executivo.txt")))
    return False

def main():
    tok = chamar("Autenticacao/Autenticar", "POST")["dados"]
    agora = datetime.now(timezone(timedelta(hours=-3)))
    hoje = agora.date()
    corte = (hoje - timedelta(days=DIAS))
    ult = chamar("Edicao/ObterUltimaEdicaoPublicada", token=tok).get("dados") or {}
    ultima_data = (ult.get("dataPublicacao") or "")[:10] or None
    calendario = listar_calendario(tok, corte, hoje)
    os.makedirs(SAIDA, exist_ok=True)
    status = {"coletado_em_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "ultima_edicao": ultima_data, "edicoes": [], "erros": []}
    tmpdir = tempfile.mkdtemp(prefix="jornalmg_")
    datas = sorted({c["data"] for c in calendario if datetime.fromisoformat(c["data"]).date() >= corte})
    if ultima_data and datetime.fromisoformat(ultima_data).date() >= corte and ultima_data not in datas:
        datas.append(ultima_data)
    for data in datas:
        cal = [c for c in calendario if c["data"] == data]
        alvos = []  # dicts: id, extra, sistema, edicao/caderno
        try:
            novas = edicoes_da_data(tok, data)
        except Exception as ex:
            status["erros"].append({"data": data, "erro": f"ObterEdicoesPorDataPublicacao falhou: {ex!r}"})
            print("ERRO", data, repr(ex)); continue
        if novas:
            for ed in novas:
                cad = caderno_executivo(ed)
                if not cad:
                    status["erros"].append({"data": data, "id_edicao": ed.get("id"),
                                            "erro": "Diário do Executivo não encontrado entre os cadernos publicados"})
                    continue
                alvos.append({"id": cad["id"], "extra": bool(ed.get("extra")), "sistema": "novo",
                              "edicao": ed, "caderno": cad})
        else:
            for c in cal:
                alvos.append({"id": c["id_calendario"], "extra": c["extra"], "sistema": "antigo"})
        for a in alvos:
            idc = a["id"]
            nome = f"{data}_id{idc}"
            if ja_salvo(data, idc, a["extra"]):
                continue
            pdff = os.path.join(tmpdir, nome + ".pdf")  # nome base preservado: o runner salva como JornalMG_<nome>.pdf
            txttmp = os.path.join(tmpdir, nome + "_executivo.txt")
            try:
                if a["sistema"] == "novo":
                    nbytes, disp = baixar_novo(tok, idc, pdff)
                else:
                    nbytes, r_ant = baixar_antigo(tok, idc, pdff)
                ok, achadas, motivo = validar_data(pdff, data)
                if not ok:
                    msg = f"REJEITADO {nome}: {motivo}. Nada foi salvo."
                    status["erros"].append({"data": data, "id": idc, "erro": msg, "datas_no_pdf": achadas})
                    print(msg)
                    continue
                p = sh(["pdftotext", pdff, txttmp])
                if p.returncode != 0 or not os.path.exists(txttmp):
                    raise RuntimeError(f"pdftotext falhou (rc={p.returncode}): {p.stderr.strip()[:200]}")
                if a["sistema"] == "novo":
                    ed, cad = a["edicao"], a["caderno"]
                    sumario = {"data": data, "id": idc, "extra": a["extra"],
                               "cadernos": [{"descricao": cad.get("nome"),
                                             "secoes": [{"descricao": s.get("nome"), "ordem": s.get("ordem")}
                                                        for s in sorted(cad.get("secoesPublicadas") or [],
                                                                        key=lambda s: (s.get("ordem") or 0))]}],
                               "chaves_resposta": sorted(ed.keys()),
                               "sistema": "novo (api/v1/Edicao)", "id_edicao": ed.get("id"),
                               "ano_edicao": ed.get("anoEdicao"), "numero_edicao": ed.get("numeroEdicao"),
                               "paginas": paginas_pdf(pdff), "data_validada_no_pdf": sorted(set(achadas))}
                else:
                    r = r_ant
                    sumario = {"data": data, "id": idc, "extra": a["extra"],
                               "cadernos": [{"descricao": c["descricao"], "secoes": c["secoes"]} for c in r["cadernos"]],
                               "chaves_resposta": [k for k in r.keys()],
                               "data_validada_no_pdf": sorted(set(achadas))}
                txtf = os.path.join(SAIDA, f"{nome}_executivo.txt")
                shutil.move(txttmp, txtf)
                json.dump(sumario, open(os.path.join(SAIDA, f"{nome}_sumario.json"), "w"), ensure_ascii=False, indent=1)
                status["edicoes"].append({"data": data, "id": idc, "bytes_pdf": nbytes, "pdftotext_rc": p.returncode,
                                          "sistema": a["sistema"], "data_validada_no_pdf": sorted(set(achadas)),
                                          "paginas": sumario.get("paginas")})
                print("OK", nome, nbytes, "data no PDF:", sorted(set(achadas)))
            except Exception as ex:
                status["erros"].append({"data": data, "id": idc, "erro": repr(ex)})
                print("ERRO", nome, repr(ex))
            finally:
                for f in (pdff, txttmp):
                    if os.path.exists(f):
                        os.remove(f)
    shutil.rmtree(tmpdir, ignore_errors=True)
    json.dump(status, open(os.path.join(SAIDA, "status.json"), "w"), ensure_ascii=False, indent=1)
    return 1 if status["erros"] else 0

if __name__ == "__main__":
    sys.exit(main())
