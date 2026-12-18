"""
HAlexandre - Estreias no Cinema
Busca as estreias dos cinemas no Brasil (base TMDB), pega o link de cada
filme no IMDb e gera o arquivo site/estreias.ics, que o iPhone assina.
Roda sozinho todo dia pelo GitHub Actions.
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
DIAS_A_FRENTE = int(os.environ.get("DIAS_A_FRENTE", "365"))
MAX_FILMES = int(os.environ.get("MAX_FILMES", "120"))
POPULARIDADE_MIN = float(os.environ.get("POPULARIDADE_MIN", "2"))
SAIDA = os.environ.get("SAIDA", "site/estreias.ics")


def tmdb(caminho, **params):
    params.setdefault("language", "pt-BR")
    headers = {"accept": "application/json"}
    if len(CHAVE) > 40:  # token de leitura (v4)
        headers["Authorization"] = f"Bearer {CHAVE}"
    else:                # chave da API (v3)
        params["api_key"] = CHAVE
    url = f"{API}{caminho}?{urllib.parse.urlencode(params)}"
    for tentativa in range(4):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:
            if tentativa == 3:
                raise
            time.sleep(2 * (tentativa + 1))


def data_no_brasil(detalhes):
    """Data de estreia nos cinemas do Brasil (tipo 3 = cinema, 2 = limitado)."""
    for pais in detalhes.get("release_dates", {}).get("results", []):
        if pais.get("iso_3166_1") != "BR":
            continue
        datas = sorted(
            (d for d in pais.get("release_dates", []) if d.get("type") in (2, 3)),
            key=lambda d: (d["type"] != 3, d["release_date"]),
        )
        if datas:
            return dt.date.fromisoformat(datas[0]["release_date"][:10])
    return None


def buscar_filmes(hoje):
    fim = hoje + dt.timedelta(days=DIAS_A_FRENTE)
    vistos, candidatos = set(), []
    for pagina in range(1, 21):
        r = tmdb(
            "/discover/movie",
            region="BR",
            with_release_type="2|3",
            **{"release_date.gte": (hoje - dt.timedelta(days=7)).isoformat(), "release_date.lte": fim.isoformat()},
            sort_by="popularity.desc",
            include_adult="false",
            page=pagina,
        )
        for f in r.get("results", []):
            if f["id"] not in vistos and f.get("popularity", 0) >= POPULARIDADE_MIN:
                vistos.add(f["id"])
                candidatos.append(f)
        if pagina >= r.get("total_pages", 1) or len(candidatos) >= MAX_FILMES:
            break

    filmes = []
    for f in candidatos[:MAX_FILMES]:
        d = tmdb(f"/movie/{f['id']}", append_to_response="release_dates")
        estreia = data_no_brasil(d)
        if not estreia or not (hoje - dt.timedelta(days=7) <= estreia <= fim):
            continue
        filmes.append({
            "id": d["id"],
            "titulo": d.get("title") or d.get("original_title"),
            "original": d.get("original_title"),
            "estreia": estreia,
            "sinopse": (d.get("overview") or "").strip(),
            "generos": ", ".join(g["name"] for g in d.get("genres", [])),
            "duracao": d.get("runtime") or 0,
            "imdb": d.get("imdb_id"),
            "popularidade": round(f.get("popularity", 0), 1),
        })
    filmes.sort(key=lambda x: (x["estreia"], x["titulo"]))
    return filmes


def esc(txt):
    return (txt.replace("\\", "\\\\").replace(";", "\\;")
               .replace(",", "\\,").replace("\r", "").replace("\n", "\\n"))


def dobrar(linha):
    """Quebra linhas longas a cada 75 bytes, como o padrão de calendário exige."""
    b = linha.encode("utf-8")
    if len(b) <= 75:
        return linha
    partes, atual = [], b""
    for ch in linha:
        cb = ch.encode("utf-8")
        limite = 75 if not partes else 74
        if len(atual) + len(cb) > limite:
            partes.append(atual.decode("utf-8"))
            atual = b""
        atual += cb
    partes.append(atual.decode("utf-8"))
    return "\r\n ".join(partes)


def montar_ics(filmes, agora):
    stamp = agora.strftime("%Y%m%dT%H%M%SZ")
    L = [
        "BEGIN:VCALENDAR", "VERSION:2.0",
        "PRODID:-//HAlexandre//Estreias Cinema//PT", "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH", "X-WR-CALNAME:🎬 Estreias no Cinema",
        "X-WR-CALDESC:Estreias nos cinemas do Brasil com link do IMDb - HAlexandre",
        "X-WR-TIMEZONE:America/Sao_Paulo",
        "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "X-PUBLISHED-TTL:PT12H",
    ]
    for f in filmes:
        imdb = (f"https://www.imdb.com/title/{f['imdb']}/" if f["imdb"]
                else "https://www.imdb.com/find/?q=" + urllib.parse.quote(f["original"] or f["titulo"]))
        linhas = []
        if f["original"] and f["original"] != f["titulo"]:
            linhas.append(f"Título original: {f['original']}")
        if f["generos"]:
            linhas.append(f"Gênero: {f['generos']}")
        if f["duracao"]:
            linhas.append(f"Duração: {f['duracao'] // 60}h{f['duracao'] % 60:02d}")
        if f["sinopse"]:
            linhas.append("")
            linhas.append(f["sinopse"])
        linhas += ["", f"IMDb: {imdb}"]
        L += [
            "BEGIN:VEVENT",
            f"UID:tmdb-{f['id']}@halexandre",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{f['estreia']:%Y%m%d}",
            f"DTEND;VALUE=DATE:{f['estreia'] + dt.timedelta(days=1):%Y%m%d}",
            f"SUMMARY:🎬 {esc(f['titulo'])}",
            f"DESCRIPTION:{esc(chr(10).join(linhas))}",
            f"URL:{imdb}",
            "TRANSP:TRANSPARENT",
            "BEGIN:VALARM", "TRIGGER;RELATED=START:PT10H", "ACTION:DISPLAY",
            f"DESCRIPTION:{esc('Estreia hoje: ' + f['titulo'])}",
            "END:VALARM", "END:VEVENT",
        ]
    L.append("END:VCALENDAR")
    return "\r\n".join(dobrar(x) for x in L) + "\r\n"


def main():
    if not CHAVE:
        sys.exit("Falta a chave do TMDB (segredo TMDB_API_KEY no GitHub).")
    agora = dt.datetime.now(dt.timezone.utc)
    hoje = (agora - dt.timedelta(hours=3)).date()
    filmes = buscar_filmes(hoje)
    if len(filmes) < 5:
        sys.exit(f"Só {len(filmes)} filmes encontrados; mantendo o calendário anterior.")
    os.makedirs(os.path.dirname(SAIDA) or ".", exist_ok=True)
    with open(SAIDA, "w", encoding="utf-8", newline="") as arq:
        arq.write(montar_ics(filmes, agora))
    # lista em JSON para os avisos semanais do Telegram (repositório Alertas_Telegram)
    with open(os.path.join(os.path.dirname(SAIDA) or ".", "estreias.json"), "w", encoding="utf-8") as arq:
        json.dump({"atualizado_em": agora.isoformat(),
                   "filmes": [dict(f, estreia=f["estreia"].isoformat()) for f in filmes]},
                  arq, ensure_ascii=False, indent=1)
    print(f"{len(filmes)} estreias gravadas em {SAIDA}")


if __name__ == "__main__":
    main()
