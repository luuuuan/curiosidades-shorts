"""Memória do robô, na pasta estado/ (que é o branch "estado" do repositório: os
workflows baixam esse branch nela e salvam lá no fim; o main só tem o código).

- estado/roteiros/<id>.json : roteiro de cada vídeo enviado pra aprovação
- estado/diretrizes.md      : regras que você foi ensinando com os pedidos de ajuste
"""
import json
import secrets
from datetime import datetime, timedelta
from pathlib import Path

PASTA = Path(__file__).with_name("estado")
ROTEIROS = PASTA / "roteiros"
DIRETRIZES = PASTA / "diretrizes.md"
PENDENTES = PASTA / "pendentes"  # tarefas que falharam e esperam o botão "Tentar de novo"
AJUSTES = PASTA / "ajustes.json"  # escolhas feitas pelo Telegram (ex.: postagem automática)
AGENDADOS = PASTA / "agendados.json"  # vídeos programados esperando o horário


def agendados() -> list[dict]:
    try:
        return json.loads(AGENDADOS.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def salvar_agendados(lista: list[dict]) -> None:
    PASTA.mkdir(parents=True, exist_ok=True)
    AGENDADOS.write_text(json.dumps(sorted(lista, key=lambda a: a["quando"]),
                                    ensure_ascii=False, indent=2), encoding="utf-8")


def ajuste(chave: str, padrao=None):
    try:
        return json.loads(AJUSTES.read_text(encoding="utf-8")).get(chave, padrao)
    except (FileNotFoundError, json.JSONDecodeError):
        return padrao


def salvar_ajuste(chave: str, valor) -> None:
    try:
        dados = json.loads(AJUSTES.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        dados = {}
    dados[chave] = valor
    PASTA.mkdir(parents=True, exist_ok=True)
    AJUSTES.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


def novo_id() -> str:
    """Data e hora + 2 dígitos sorteados (ex.: 2026120312000047).

    Os dígitos sorteados evitam que duas execuções em paralelo no GitHub (máquinas
    diferentes, sem ver os arquivos uma da outra) criem o mesmo id no mesmo segundo.
    Só números, porque o id vai nos botões e no '#id' das mensagens do Telegram."""
    while True:
        vid = datetime.now().strftime("%Y%m%d%H%M%S") + f"{secrets.randbelow(100):02d}"
        if not (ROTEIROS / f"{vid}.json").exists() and not (PENDENTES / f"{vid}.json").exists():
            return vid


def data_do_id(vid: str) -> datetime | None:
    """Quando o id foi criado (os 14 primeiros dígitos são a data e a hora)."""
    try:
        return datetime.strptime(vid[:14], "%Y%m%d%H%M%S")
    except ValueError:
        return None


def salvar_roteiro(video_id: str, roteiro: dict) -> None:
    ROTEIROS.mkdir(parents=True, exist_ok=True)
    (ROTEIROS / f"{video_id}.json").write_text(
        json.dumps(roteiro, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def carregar_roteiro(video_id: str) -> dict | None:
    arquivo = ROTEIROS / f"{video_id}.json"
    if arquivo.exists():
        return json.loads(arquivo.read_text(encoding="utf-8"))
    return None


def titulos_gerados(limite: int = 60) -> list[str]:
    """Títulos já gerados (aprovados ou não), para não repetir tema."""
    if not ROTEIROS.exists():
        return []
    arquivos = sorted(ROTEIROS.glob("*.json"), reverse=True)[:limite]
    titulos = []
    for a in arquivos:
        try:
            titulos.append(json.loads(a.read_text(encoding="utf-8"))["titulo"])
        except (KeyError, json.JSONDecodeError):
            pass
    return titulos


def diretrizes() -> str:
    if not DIRETRIZES.exists():
        return ""
    linhas = [l for l in DIRETRIZES.read_text(encoding="utf-8").splitlines()
              if l.startswith("- ")]
    return "\n".join(linhas)


def adicionar_regra(regra: str) -> None:
    PASTA.mkdir(parents=True, exist_ok=True)
    if not DIRETRIZES.exists():
        DIRETRIZES.write_text(
            "# Regras do canal\n\nAprendidas com os seus pedidos de ajuste no Telegram. "
            "Pode editar ou apagar linhas à vontade.\n\n", encoding="utf-8"
        )
    with open(DIRETRIZES, "a", encoding="utf-8") as f:
        f.write(f"- {regra.strip()}\n")


def salvar_pendente(tarefa: dict) -> str:
    """Guarda o que falhou (ex.: {"acao": "refazer", "vid": ..., "feedback": ...})."""
    PENDENTES.mkdir(parents=True, exist_ok=True)
    limpar_pendentes()
    pid = novo_id()
    (PENDENTES / f"{pid}.json").write_text(json.dumps(tarefa, ensure_ascii=False), encoding="utf-8")
    return pid


def pegar_pendente(pid: str) -> dict | None:
    """Lê e apaga a tarefa (cada botão só roda uma vez)."""
    arquivo = PENDENTES / f"{pid}.json"
    if not arquivo.exists():
        return None
    tarefa = json.loads(arquivo.read_text(encoding="utf-8"))
    arquivo.unlink()
    return tarefa


def limpar_pendentes(dias: int = 3, agora: datetime | None = None) -> int:
    """Apaga as tarefas de 'Tentar de novo' com mais de X dias (ninguém vai tocar mais nelas).
    Usa a data do nome do arquivo: no GitHub a data de modificação é sempre a do checkout."""
    if not PENDENTES.exists():
        return 0
    limite = (agora or datetime.now()) - timedelta(days=dias)
    apagadas = 0
    for arquivo in PENDENTES.glob("*.json"):
        criada = data_do_id(arquivo.stem)
        if criada and criada < limite:
            arquivo.unlink()
            apagadas += 1
    return apagadas
