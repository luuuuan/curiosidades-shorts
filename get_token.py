"""Rode UMA VEZ no seu PC para pegar o refresh token do YouTube.

1. Baixe o client_secret.json do Google Cloud (OAuth, tipo "App para computador")
   e coloque nesta pasta.
2. pip install google-auth-oauthlib
3. python get_token.py  -> abre o navegador, entre com a conta e ESCOLHA O CANAL.
4. Copie os valores impressos para os Secrets do GitHub.
   Para o segundo canal (cortes), rode de novo, escolha o outro canal e salve
   o token como YT2_REFRESH_TOKEN.
"""
import glob
import json
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

# aceita qualquer nome que comece com client_secret (ex.: client_secret_curiosidade.json)
arquivos = sorted(glob.glob("client_secret*.json"))
if not arquivos:
    sys.exit("Não achei o client_secret*.json nesta pasta. Baixe no Google Cloud e coloque aqui.")
if len(arquivos) > 1:
    print(f"Achei {len(arquivos)} arquivos; usando {arquivos[0]}: {', '.join(arquivos)}")
ARQUIVO = arquivos[0]

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    # métricas de verdade (retenção, tempo assistido, de onde vêm as views).
    # Precisa ativar a "YouTube Analytics API" no mesmo projeto do Google Cloud.
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]

flow = InstalledAppFlow.from_client_secrets_file(ARQUIVO, SCOPES)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")

with open(ARQUIVO) as f:
    dados = json.load(f)
    dados = dados.get("installed") or dados.get("web")

print("\nCopie para os Secrets do GitHub (só o valor, sem espaços):\n")
print("Nome: YT_CLIENT_ID")
print(dados["client_id"] + "\n")
print("Nome: YT_CLIENT_SECRET")
print(dados["client_secret"] + "\n")
print("Nome: YT_REFRESH_TOKEN  (canal de cortes: YT2_REFRESH_TOKEN)")
print(creds.refresh_token)
