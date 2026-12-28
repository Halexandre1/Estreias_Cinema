import datetime as dt
from playwright.sync_api import sync_playwright
h = dt.date.today(); i = h - dt.timedelta(days=10)
U = {'sgs': 'https://api.bcb.gov.br/dados/serie/bcdata.sgs.1/dados/ultimos/3?formato=json',
     'olinda': f"https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/CotacaoDolarPeriodo(dataInicial=@i,dataFinalCotacao=@f)?@i='{i:%m-%d-%Y}'&@f='{h:%m-%d-%Y}'&$format=json&$orderby=dataHoraCotacao%20desc&$top=1"}
print('== agora', dt.datetime.now(dt.timezone.utc))
JS = """async (u)=>{const t=Date.now();try{const r=await fetch(u,{credentials:'omit'});return [r.status,Date.now()-t+'ms',(await r.text()).slice(0,400)]}catch(e){return ['BLOQUEADO',String(e)]}}"""
with sync_playwright() as p:
    for n in ('chrome',):
        b = p.chromium.launch(channel='chrome'); pg = b.new_page()
        pg.goto('https://halexandre1.github.io/Estreias_Cinema/em_cartaz.json')
        for k, u in U.items():
            for _ in range(2): print(n, k, pg.evaluate(JS, u))
            r = pg.request.get(u, headers={'Origin': 'https://halexandre1.github.io'}); print('   cabecalhos', {a: v for a, v in r.headers.items() if a.startswith('access-control') or a in ('cache-control', 'content-type')})
        b.close()
