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
PAGINAS_RECENTES = 10        # 20 filmes por página
ANO_INICIAL = 1970           # anos mais antigos: top 200 de cada
PAGINAS_ANTIGOS = 10
PAGINAS_TODOS_TEMPOS = 50    # top 1.000 de todos os tempos
REVALIDAR_DIAS = 30          # filmes antigos: atualiza os dados a cada 30 dias
SAIDA = "site/bilheteria.json"
SAIDA_DET = "site/detalhes.json"   # sinopse, elenco, diretor e trailer (carregado só ao abrir um filme)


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
    d = tmdb(f"/movie/{fid}", append_to_response="release_dates,credits,videos",
             include_video_language="pt,en,null")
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
        "_det": extras(d),
    }


def extras(d):
    cred = d.get("credits") or {}
    diretor = [c["name"] for c in cred.get("crew", []) if c.get("job") == "Director"][:2]
    elenco = [c["name"] for c in sorted(cred.get("cast", []), key=lambda c: c.get("order", 99))][:6]
    videos = [v for v in (d.get("videos") or {}).get("results", []) if v.get("site") == "YouTube"]
    videos.sort(key=lambda v: (v.get("type") != "Trailer", v.get("iso_639_1") != "pt", not v.get("official")))
    sinopse = (d.get("overview") or "").strip()
    return {"sinopse": sinopse[:600], "diretor": diretor, "elenco": elenco,
            "trailer": videos[0]["key"] if videos else "", "tagline": (d.get("tagline") or "").strip()}


# Índice de preços ao consumidor dos EUA (CPI-U, média anual) para corrigir pela inflação.
# Valores de reserva (BLS); os anos mais recentes vêm da API do BLS quando ela responde.
CPI_RESERVA = {1937: 14.4, 1939: 13.9, 1942: 16.3, 1950: 24.1, 1957: 28.1, 1961: 29.9, 1965: 31.5,
               1967: 33.4, 1972: 41.8, 1973: 44.4, 1975: 53.8, 1976: 56.9, 1977: 60.6, 1978: 65.2,
               1979: 72.6, 1980: 82.4, 1981: 90.9, 1982: 96.5, 1983: 99.6, 1984: 103.9, 1985: 107.6,
               1986: 109.6, 1987: 113.6, 1988: 118.3, 1989: 124.0, 1990: 130.7, 1991: 136.2,
               1992: 140.3, 1993: 144.5, 1994: 148.2, 1995: 152.4, 1996: 156.9, 1997: 160.5,
               1998: 163.0, 1999: 166.6, 2000: 172.2, 2001: 177.1, 2002: 179.9, 2003: 184.0,
               2004: 188.9, 2005: 195.3, 2006: 201.6, 2007: 207.342, 2008: 215.303, 2009: 214.537,
               2010: 218.056, 2011: 224.939, 2012: 229.594, 2013: 232.957, 2014: 236.736,
               2015: 237.017, 2016: 240.007, 2017: 245.120, 2018: 251.107, 2019: 255.657,
               2020: 258.811, 2021: 270.970, 2022: 292.655, 2023: 304.702, 2024: 313.689}


def inflacao(ano_atual):
    indices = {a: v for a, v in CPI_RESERVA.items()}
    fonte = "tabela de reserva (BLS)"
    try:
        corpo = json.dumps({"seriesid": ["CUUR0000SA0"], "startyear": str(ano_atual - 9),
                            "endyear": str(ano_atual)}).encode()
        req = urllib.request.Request("https://api.bls.gov/publicAPI/v1/timeseries/data/", data=corpo,
                                     headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            dados = json.load(r)
        por_ano = {}
        for x in dados["Results"]["series"][0]["data"]:
            if x["period"].startswith("M") and x["period"] != "M13":
                try:
                    por_ano.setdefault(int(x["year"]), []).append(float(x["value"]))
                except ValueError:  # mês sem divulgação (ex.: "-")
                    continue
        for a, vals in por_ano.items():
            if len(vals) >= 3:   # ano com poucos meses ainda não entra
                indices[a] = round(sum(vals) / len(vals), 3)
        fonte = "BLS (CPI-U dos EUA)"
    except Exception as e:  # noqa: BLE001
        print("Inflação: API do BLS indisponível, usando tabela de reserva:", e)
    base = max(indices)
    return {"base": base, "fonte": fonte, "indices": {str(a): v for a, v in sorted(indices.items())}}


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
    try:
        with open(SAIDA_DET, encoding="utf-8") as f:
            det_cache = {int(k): v for k, v in json.load(f).items()}
    except Exception:  # noqa: BLE001
        det_cache = {}
    detalhes_out = {}

    ids = []
    ids += ids_discover(PAGINAS_TODOS_TEMPOS)
    for ano in range(ano_atual - ANOS_RECENTES + 1, ano_atual + 1):
        ids += ids_discover(PAGINAS_RECENTES, primary_release_year=ano)
    for ano in range(ANO_INICIAL, ano_atual - ANOS_RECENTES + 1):
        ids += ids_discover(PAGINAS_ANTIGOS, primary_release_year=ano)
    ids = list(dict.fromkeys(ids))
    print(len(ids), "filmes candidatos")

    limite_cache = (agora.date() - dt.timedelta(days=REVALIDAR_DIAS)).isoformat()

    def precisa_buscar(fid):
        c = cache.get(fid)
        recente = c and c.get("ano", 0) >= ano_atual - 1
        return not (c and not recente and c.get("coletado_em", "") >= limite_cache and fid in det_cache)

    # busca no TMDB em paralelo (8 de cada vez) só os filmes novos, recentes ou vencidos
    from concurrent.futures import ThreadPoolExecutor

    def buscar(fid):
        try:
            return fid, detalhes(fid), None
        except Exception as e:  # noqa: BLE001
            return fid, None, e

    a_buscar = [fid for fid in ids if precisa_buscar(fid)]
    novos = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        for fid, f, erro in ex.map(buscar, a_buscar):
            if f:
                novos[fid] = f
            elif fid not in cache:
                print("Falhou", fid, erro)

    filmes, buscados = [], len(novos)
    for fid in ids:
        c = cache.get(fid)
        if fid in novos:
            f = novos[fid]
            detalhes_out[fid] = f.pop("_det")
            f["coletado_em"] = hoje
        elif c:
            f = c
            if fid in det_cache:
                detalhes_out[fid] = det_cache[fid]
        else:
            continue
        if f["receita"] >= 1_000_000 and f["ano"]:
            filmes.append(f)
    print(buscados, "consultados no TMDB;", len(filmes), "com bilheteria")
    if len(filmes) < 20:
        sys.exit(f"Poucos filmes ({len(filmes)}); mantendo o arquivo anterior.")
    filmes.sort(key=lambda f: f["receita"], reverse=True)
    dados = {
        "atualizado_em": agora.strftime("%d/%m/%Y %H:%M"),
        "dolar": cotacao_dolar(),
        "inflacao": inflacao(ano_atual),
        "filmes": filmes,
    }
    os.makedirs("site", exist_ok=True)
    with open(SAIDA, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, separators=(",", ":"))
    ids_ok = {f["id"] for f in filmes}
    with open(SAIDA_DET, "w", encoding="utf-8") as f:
        json.dump({str(k): v for k, v in detalhes_out.items() if k in ids_ok}, f,
                  ensure_ascii=False, separators=(",", ":"))
    # detalhes divididos em 100 arquivos pequenos (pelo final do código do filme):
    # ao abrir um filme, o painel baixa só uns 50 KB em vez do arquivo inteiro
    os.makedirs("site/det", exist_ok=True)
    partes = {}
    for k, v in detalhes_out.items():
        if k in ids_ok:
            partes.setdefault(int(k) % 100, {})[str(k)] = v
    for n in range(100):
        with open(f"site/det/{n:02d}.json", "w", encoding="utf-8") as f:
            json.dump(partes.get(n, {}), f, ensure_ascii=False, separators=(",", ":"))
    # elenco principal e direção, num arquivo à parte, para a busca por ator/diretor
    pessoas = {}
    for f in filmes:
        det = detalhes_out.get(f["id"]) or {}
        nomes = (det.get("elenco") or [])[:6] + (det.get("diretor") or [])
        if nomes:
            pessoas[str(f["id"])] = nomes
    with open("site/pessoas.json", "w", encoding="utf-8") as f:
        json.dump(pessoas, f, ensure_ascii=False, separators=(",", ":"))
    # resumo pequeno (top 10 de cada ano e de sempre) para o robô do Telegram responder rápido
    def top(lista):
        return [{"t": x["titulo"], "r": x["receita"], "a": x["ano"]} for x in lista[:10]]
    anos = sorted({x["ano"] for x in filmes}, reverse=True)
    resumo = {"atualizado_em": dados["atualizado_em"], "dolar": dados["dolar"], "sempre": top(filmes),
              "anos": {str(a): top([x for x in filmes if x["ano"] == a]) for a in anos}}
    with open("site/bilheteria_resumo.json", "w", encoding="utf-8") as f:
        json.dump(resumo, f, ensure_ascii=False, separators=(",", ":"))
    print(len(filmes), "filmes gravados;", len(detalhes_out), "com detalhes; inflação:", dados["inflacao"]["fonte"])


if __name__ == "__main__":
    main()
