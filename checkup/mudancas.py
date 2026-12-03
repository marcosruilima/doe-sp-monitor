#!/usr/bin/env python3
"""Resumo do que mudou desde a coleta da manhã (usado pelo checkup das 16h).

Uso: python checkup/mudancas.py [--desde AAAA-MM-DDTHH:MM:SSZ]
Sem --desde, usa hoje às 15:00 UTC (12h de Brasília): tudo que as coletas da
tarde (15h BRT) trouxeram em relação ao estado do meio-dia.
Grava checkup/ultimo.json e imprime a linha MUDOU=true|false.
"""
import argparse, json, subprocess, sys, datetime as dt, os

PASTAS = {"sp": ["alesp"], "mg": ["mg"], "rj": ["rj"]}
IGNORAR = ("status.json", "/certs/", "__pycache__", "/teste/", ".pyc", ".js", ".py")
BAIXA_PRIORIDADE = ("rj/jornais/", "mg/almg/noticias.json")


def sh(*args):
    return subprocess.run(args, capture_output=True, text=True, check=False).stdout


def carregar(rev, caminho):
    txt = sh("git", "show", f"{rev}:{caminho}")
    try:
        return json.loads(txt) if txt.strip() else None
    except ValueError:
        return None


def itens(obj):
    if isinstance(obj, list):
        return {json.dumps(x, sort_keys=True, ensure_ascii=False) for x in obj}
    if isinstance(obj, dict):
        return {json.dumps([k, v], sort_keys=True, ensure_ascii=False) for k, v in obj.items()}
    return set()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde")
    a = ap.parse_args()
    agora = dt.datetime.now(dt.timezone.utc)
    desde = a.desde or agora.strftime("%Y-%m-%dT15:00:00Z")

    base = sh("git", "rev-list", "-1", f"--before={desde}", "HEAD").strip()
    commits = sh("git", "log", f"--since={desde}", "--pretty=format:%H").split()
    saida = {
        "gerado_em_utc": agora.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "janela_desde_utc": desde,
        "commit_base": base or None,
        "mudou": False,
        "mudou_so_noticias": False,
        "estados": {},
        "status": {},
    }
    if not commits or not base:
        saida["observacao"] = ("sem commits na janela" if not commits else
                               "commit base fora do historico raso; comparacao impossivel")
        saida["mudou"] = bool(commits) and not base  # na duvida, deixa o checkup rodar
    else:
        arquivos = sh("git", "diff", "--name-status", base, "HEAD").splitlines()
        relevante = False
        for linha in arquivos:
            partes = linha.split("\t")
            tipo, caminho = partes[0][0], partes[-1]
            if tipo == "D":  # remocoes (retencao de 7 dias do DOERJ etc.) nao sao novidade
                continue
            if any(x in caminho for x in IGNORAR):
                continue
            uf = next((u for u, ps in PASTAS.items() if caminho.split("/")[0] in ps), None)
            if not uf:
                continue
            reg = {"arquivo": caminho, "tipo": {"A": "novo", "M": "alterado", "D": "removido"}.get(tipo, tipo)}
            if tipo == "M" and caminho.endswith(".json"):
                velho, novo = itens(carregar(base, caminho)), itens(carregar("HEAD", caminho))
                reg["itens_novos"] = len(novo - velho)
                reg["itens_removidos"] = len(velho - novo)
                reg["exemplos_novos"] = sorted(novo - velho)[:5]
            reg["baixa_prioridade"] = caminho.startswith(BAIXA_PRIORIDADE)
            saida["estados"].setdefault(uf, []).append(reg)
            if not reg["baixa_prioridade"]:
                relevante = True
        todos = [r for v in saida["estados"].values() for r in v]
        saida["mudou"] = bool(todos)
        saida["mudou_so_noticias"] = bool(todos) and not relevante

    for nome, caminho in {"alesp": "alesp/dados/status.json", "almg": "mg/almg/status.json",
                          "jornal_mg": "mg/jornal/status.json", "alerj": "rj/alerj/status.json",
                          "doerj": "rj/doerj/status.json"}.items():
        try:
            d = json.load(open(caminho))
            saida["status"][nome] = {"coletado_em_utc": d.get("coletado_em_utc"), "erros": d.get("erros", [])}
        except Exception as e:  # noqa
            saida["status"][nome] = {"erro_leitura": str(e)}

    os.makedirs("checkup", exist_ok=True)
    with open("checkup/ultimo.json", "w", encoding="utf-8") as f:
        json.dump(saida, f, ensure_ascii=False, indent=1)
    print("MUDOU=" + ("true" if saida["mudou"] and not saida["mudou_so_noticias"] else "false"))


if __name__ == "__main__":
    sys.exit(main())
