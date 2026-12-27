"""Filmes em cartaz nos dois cinemas do Herbert, lidos da página pública de cada cinema no Ingresso.com.

Gera site/em_cartaz.json. Sem chave, sem login e sem IA: são só 2 páginas por rodada.
A página mostra apenas as sessões que ainda faltam no dia; por isso cada filme fica na lista
por DIAS_GUARDA dias depois da última vez em que foi visto.
Se o site recusar ou mudar, a rotina avisa, não insiste e mantém o que já tinha (que vence sozinho).
"""
import datetime
import json
import os
import re
import time
import urllib.parse
import urllib.request

CINEMAS = {
    "cineflix": ("cineflix-aparecida-de-goiania", "aparecida-de-goiania"),
    "flamboyant": ("cinemark-flamboyant-goiania", "goiania"),
}
DIAS_GUARDA = 2
MAX_FILMES = 40
SAIDA = os.path.join("site", "em_cartaz.json")
AGENTE = "EstreiasCinema/1.0 (uso pessoal; +https://github.com/Halexandre1/Estreias_Cinema)"
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,119}")


def baixar(slug, cidade):
    url = "https://www.ingresso.com/cinema/%s?city=%s" % (slug, cidade)
    pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE, "Accept-Language": "pt-BR"})
    with urllib.request.urlopen(pedido, timeout=30) as r:
        if urllib.parse.urlsplit(r.geturl()).hostname != "www.ingresso.com":
            raise ValueError("a página levou para outro site")
        return r.read(6_000_000).decode("utf-8", "replace")


def limpo(texto, limite):
    return re.sub(r"[\x00-\x1f\x7f<>\s]+", " ", str(texto or "")).strip()[:limite]


def ler_pagina(html, slug_cinema):
    """Devolve os filmes da página. Erro se o formato mudou ou se não for o cinema certo."""
    partes = re.findall(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)', html, re.S)
    texto = "".join(json.loads('"' + p + '"') for p in partes)
    leitor = json.JSONDecoder()
    pilha = [leitor.raw_decode(texto, m.start())[0] for m in re.finditer(r'\{"state":\{"mutations"', texto)]
    if not pilha:
        raise ValueError("o formato da página mudou")
    filmes, achou_cinema = {}, False
    while pilha:
        n = pilha.pop()
        if isinstance(n, list):
            pilha.extend(n)
        elif isinstance(n, dict):
            chave = n.get("urlKey")
            if chave == slug_cinema:
                achou_cinema = True
            elif "siteURLByTheater" in n and isinstance(chave, str) and SLUG.fullmatch(chave):
                titulo = limpo(n.get("title"), 120)
                generos = n.get("genres") if isinstance(n.get("genres"), list) else []
                if titulo:
                    filmes[chave] = {"titulo": titulo, "generos": limpo(", ".join(g for g in generos if isinstance(g, str)), 80)}
            pilha.extend(n.values())
    if not achou_cinema:
        raise ValueError("a página não é do cinema esperado")
    if not filmes and re.search(r"/filme/[a-z0-9-]+", texto):
        raise ValueError("há filmes na página, mas não consegui ler")
    return filmes


def juntar(antes, vistos, hoje):
    """Une o que já estava guardado com o que foi visto agora e tira o que venceu."""
    limite = (hoje - datetime.timedelta(days=DIAS_GUARDA)).isoformat()
    todos = {}
    for f in antes:
        cinemas = {c: d for c, d in f.get("cinemas", {}).items() if c in CINEMAS and limite <= d <= hoje.isoformat()}
        if cinemas and SLUG.fullmatch(f.get("slug", "")):
            todos[f["slug"]] = {"slug": f["slug"], "titulo": f["titulo"], "generos": f.get("generos", ""), "cinemas": cinemas}
    for cinema, filmes in vistos.items():
        for slug, f in filmes.items():
            t = todos.setdefault(slug, {"slug": slug, "cinemas": {}})
            t.update(f)
            t["cinemas"][cinema] = hoje.isoformat()
    ordem = sorted(todos.values(), key=lambda f: (-len(f["cinemas"]), f["titulo"].casefold()))
    return ordem[:MAX_FILMES]


def main():
    agora = datetime.datetime.now(datetime.timezone.utc)
    hoje = (agora - datetime.timedelta(hours=3)).date()
    try:
        with open(SAIDA, encoding="utf-8") as a:
            antes = json.load(a)["filmes"]
    except (OSError, ValueError, KeyError):
        antes = []
    vistos = {}
    for i, (cinema, (slug, cidade)) in enumerate(CINEMAS.items()):
        if i:
            time.sleep(3)
        try:
            vistos[cinema] = ler_pagina(baixar(slug, cidade), slug)
            print(cinema, "->", len(vistos[cinema]), "filme(s)")
        except Exception as e:  # um cinema com problema não derruba o outro nem o calendário
            print("::warning::Em cartaz: não consegui ler %s (%s: %s)" % (cinema, type(e).__name__, e))
    if not vistos:
        return
    filmes = juntar(antes, vistos, hoje)
    provisorio = SAIDA + ".novo"
    with open(provisorio, "w", encoding="utf-8") as a:
        json.dump({"atualizado_em": agora.isoformat(timespec="seconds"), "filmes": filmes}, a, ensure_ascii=False, indent=1)
    os.replace(provisorio, SAIDA)
    print("Em cartaz:", len(filmes))


if __name__ == "__main__":
    main()
