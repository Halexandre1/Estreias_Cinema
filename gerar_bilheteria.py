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
ANOS_ATRAS = int(os.environ.get("ANOS_ATRAS", "2"))   # ano atual + 2 anteriores
PAGINAS_POR_ANO = int(os.environ.get("PAGINAS_POR_ANO", "8"))  # 20 filmes por página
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


def cotacao_dolar():
    try:
        req = urllib.request.Request("https://economia.awesomeapi.com.br/json/last/USD-BRL",
                                     headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.load(r)["USDBRL"]
        return {"valor": round(float(d["bid"]), 4), "data": d.get("create_date", "")[:10]}
    except Exception as e:  # noqa: BLE001
        print("Cotação do dólar indisponível:", e)
        return None


def main():
    if not CHAVE:
        sys.exit("Falta a chave do TMDB.")
    ano_atual = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=3)).year
    filmes = []
    for ano in range(ano_atual - ANOS_ATRAS, ano_atual + 1):
        ids = []
        for pagina in range(1, PAGINAS_POR_ANO + 1):
            r = tmdb("/discover/movie", primary_release_year=ano, sort_by="revenue.desc",
                     include_adult="false", page=pagina)
            ids += [f["id"] for f in r.get("results", [])]
            if pagina >= r.get("total_pages", 1):
                break
        for fid in ids:
            d = tmdb(f"/movie/{fid}", append_to_response="release_dates")
            receita = int(d.get("revenue") or 0)
            if receita < 1_000_000:
                continue
            orc = int(d.get("budget") or 0)
            filmes.append({
                "id": d["id"],
                "titulo": d.get("title") or d.get("original_title"),
                "original": d.get("original_title"),
                "ano": ano,
                "estreia": d.get("release_date", ""),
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
            })
        print(ano, "->", sum(1 for f in filmes if f["ano"] == ano), "filmes com bilheteria")
    if len(filmes) < 20:
        sys.exit(f"Poucos filmes ({len(filmes)}); mantendo o arquivo anterior.")
    filmes.sort(key=lambda f: f["receita"], reverse=True)
    dados = {
        "atualizado_em": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=3)).strftime("%d/%m/%Y %H:%M"),
        "dolar": cotacao_dolar(),
        "filmes": filmes,
    }
    os.makedirs("site", exist_ok=True)
    with open(SAIDA, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, separators=(",", ":"))
    print(len(filmes), "filmes gravados")


if __name__ == "__main__":
    main()
