"""
HAlexandre - Painel de Bilheterias
Busca no TMDB os filmes de maior bilheteria de cada ano e grava site/bilheteria.json.
Roda todo dia junto com o calendário de estreias (mesma chave TMDB_API_KEY).
"""
import datetime as dt
import json
import os
import sys
import time
import urllib.parse
import urllib.request

API = "https://api.themoviedb.org/3"
CHAVE = os.environ.get("TMDB_API_KEY", "").strip()
ANOS_RECENTES = 3            # ano atual + 2 anteriores: top 160 de cada
PAGINAS_RECENTES = 8         # 20 filmes por página
ANO_INICIAL = 1975           # anos mais antigos: top 40 de cada
PAGINAS_ANTIGOS = 2
PAGINAS_TODOS_TEMPOS = 50    # top 1.000 de todos os tempos
REVALIDAR_DIAS = 30          # filmes antigos: atualiza os dados a cada 30 dias
SAIDA = "site/bilheteria.json"


def tmdb(caminho, **params):
    params.setdefault("language", "pt-BR")
    cab = {"accept": "application/json"}
    if len(CHAVE) > 40:
        cab["Authorization"] = f"Bearer {CHAVE}"
    else:
        params["api_key"] = CHAVE
    url = f"{API}{caminho}?{urllib.parse.urlencode(params)}"
    for t in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=cab), timeout=30) as r:
                return json.load(r)
        except Exception:  # noqa: BLE001
            if t == 3:
                raise
            time.sleep(2 * (t + 1))


def estreia_br(d):
    for p in d.get("release_dates", {}).get("results", []):
        if p.get("iso_3166_1") == "BR":
            datas = sorted(x["release_date"][:10] for x in p.get("release_dates", []) if x.get("type") in (2, 3))
            if datas:
                return datas[0]
    return ""


def _json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def cotacao_dolar():
    """Dólar comercial: tenta o Banco Central (PTAX), depois outras fontes públicas."""
    hoje = dt.date.today()
    ini = (hoje - dt.timedelta(days=10)).strftime("%m-%d-%Y")
    fontes = [
        ("Banco Central (PTAX)",
         "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/CotacaoDolarPeriodo("
         f"dataInicial=@i,dataFinalCotacao=@f)?@i='{ini}'&@f='{hoje:%m-%d-%Y}'&$format=json&$orderby=dataHoraCotacao%20desc&$top=1",
         lambda d: (d["value"][0]["cotacaoVenda"], d["value"][0]["dataHoraCotacao"][:10])),
        ("AwesomeAPI", "https://economia.awesomeapi.com.br/json/last/USD-BRL",
         lambda d: (float(d["USDBRL"]["bid"]), d["USDBRL"]["create_date"][:10])),
        ("Frankfurter (BCE)", "https://api.frankfurter.app/latest?from=USD&to=BRL",
         lambda d: (d["rates"]["BRL"], d["date"])),
        ("ExchangeRate-API", "https://open.er-api.com/v6/latest/USD",
         lambda d: (d["rates"]["BRL"], d.get("time_last_update_utc", "")[:16])),
    ]
    for nome, url, ler in fontes:
        try:
            valor, data = ler(_json(url))
            print("Dólar via", nome, valor)
            return {"valor": round(float(valor), 4), "data": data, "fonte": nome}
        except Exception as e:  # noqa: BLE001
            print("Dólar:", nome, "falhou:", e)
    return None


def ids_discover(paginas, **filtro):
    ids = []
    for pagina in range(1, paginas + 1):
        r = tmdb("/discover/movie", sort_by="revenue.desc", include_adult="false", page=pagina, **filtro)
        ids += [f["id"] for f in r.get("results", [])]
        if pagina >= r.get("total_pages", 1):
            break
    return ids


def detalhes(fid):
    d = tmdb(f"/movie/{fid}", append_to_response="release_dates")
    receita = int(d.get("revenue") or 0)
    orc = int(d.get("budget") or 0)
    estreia = d.get("release_date", "") or ""
    return {
        "id": d["id"],
        "titulo": d.get("title") or d.get("original_title"),
        "original": d.get("original_title"),
        "ano": int(estreia[:4]) if estreia[:4].isdigit() else 0,
        "estreia": estreia,
        "estreia_br": estreia_br(d),
        "receita": receita,
        "orcamento": orc if orc >= 100_000 else 0,
        "generos": [g["name"] for g in d.get("genres", [])],
        "estudios": [c["name"] for c in d.get("production_companies", [])][:3],
        "paises": [c["name"] for c in d.get("production_countries", [])][:3],
        "idioma": d.get("original_language", ""),
        "nota": round(float(d.get("vote_average") or 0), 1),
        "votos": int(d.get("vote_count") or 0),
        "duracao": int(d.get("runtime") or 0),
        "imdb": d.get("imdb_id") or "",
        "poster": d.get("poster_path") or "",
    }


def main():
    if not CHAVE:
        sys.exit("Falta a chave do TMDB.")
    agora = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=3)
    hoje = agora.date().isoformat()
    ano_atual = agora.year
    # cache do arquivo anterior: filmes antigos não precisam ser buscados todo dia
    try:
        with open(SAIDA, encoding="utf-8") as f:
            cache = {x["id"]: x for x in json.load(f).get("filmes", [])}
    except Exception:  # noqa: BLE001
        cache = {}

    ids = []
    ids += ids_discover(PAGINAS_TODOS_TEMPOS)
    for ano in range(ano_atual - ANOS_RECENTES + 1, ano_atual + 1):
        ids += ids_discover(PAGINAS_RECENTES, primary_release_year=ano)
    for ano in range(ANO_INICIAL, ano_atual - ANOS_RECENTES + 1):
        ids += ids_discover(PAGINAS_ANTIGOS, primary_release_year=ano)
    ids = list(dict.fromkeys(ids))
    print(len(ids), "filmes candidatos")

    limite_cache = (agora.date() - dt.timedelta(days=REVALIDAR_DIAS)).isoformat()
    filmes, buscados = [], 0
    for fid in ids:
        c = cache.get(fid)
        recente = c and c.get("ano", 0) >= ano_atual - 1
        if c and not recente and c.get("coletado_em", "") >= limite_cache:
            f = c
        else:
            try:
                f = detalhes(fid)
                f["coletado_em"] = hoje
                buscados += 1
            except Exception as e:  # noqa: BLE001
                if not c:
                    print("Falhou", fid, e)
                    continue
                f = c
        if f["receita"] >= 1_000_000 and f["ano"]:
            filmes.append(f)
    print(buscados, "consultados no TMDB;", len(filmes), "com bilheteria")
    if len(filmes) < 20:
        sys.exit(f"Poucos filmes ({len(filmes)}); mantendo o arquivo anterior.")
    filmes.sort(key=lambda f: f["receita"], reverse=True)
    dados = {
        "atualizado_em": agora.strftime("%d/%m/%Y %H:%M"),
        "dolar": cotacao_dolar(),
        "filmes": filmes,
    }
    os.makedirs("site", exist_ok=True)
    with open(SAIDA, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, separators=(",", ":"))
    print(len(filmes), "filmes gravados")


if __name__ == "__main__":
    main()
