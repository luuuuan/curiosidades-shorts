"""Postagens programadas: horários fixos do dia em que os vídeos aprovados vão ao ar.

O YouTube publica sozinho no horário (publishAt). O Facebook e a legenda do TikTok saem
pelo workflow "Publicar programados", que roda a cada 15 minutos e confere a fila.
"""
from datetime import datetime, timedelta, timezone

import estado

FUSO = timezone(timedelta(hours=-3))  # Brasília
ANTECEDENCIA = timedelta(minutes=20)  # o YouTube pede publishAt no futuro, com folga
PRESET = ["09:00", "13:00", "17:00", "20:00"]
DIAS = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]


def agora() -> datetime:
    return datetime.now(FUSO)


def horarios() -> list[str]:
    return list(estado.ajuste("horarios", []) or [])


def intervalo_dias() -> int:
    """1 = posta todo dia; 2 = dia sim, dia não; 3 = a cada 3 dias..."""
    try:
        return max(1, int(estado.ajuste("intervalo_dias", 1) or 1))
    except (TypeError, ValueError):
        return 1


def definir_intervalo(dias: int, hoje=None) -> None:
    """A contagem começa hoje: hoje é dia de postar, o próximo é daqui a `dias` dias."""
    estado.salvar_ajuste("intervalo_dias", max(1, int(dias)))
    estado.salvar_ajuste("intervalo_base", (hoje or agora().date()).isoformat())


def dia_de_postar(dia) -> bool:
    n = intervalo_dias()
    if n == 1:
        return True
    from datetime import date
    base = date.fromisoformat(estado.ajuste("intervalo_base") or agora().date().isoformat())
    return (dia - base).days % n == 0


def descrever_intervalo() -> str:
    n = intervalo_dias()
    return "todo dia" if n == 1 else ("dia sim, dia não" if n == 2 else f"a cada {n} dias")


def ler_horarios(texto: str) -> list[str]:
    """'9 13h 17:30' -> ['09:00', '13:00', '17:30'] (ignora o que não for horário)."""
    saida = set()
    for parte in texto.replace(",", " ").split():
        p = parte.lower().rstrip("h").replace("h", ":")
        h, _, m = p.partition(":")
        if h.isdigit() and (not m or m.isdigit()):
            hh, mm = int(h), int(m or 0)
            if 0 <= hh < 24 and 0 <= mm < 60:
                saida.add(f"{hh:02d}:{mm:02d}")
    return sorted(saida)


def proximo_horario(momento: datetime | None = None) -> datetime | None:
    """Próximo horário livre (sem outro vídeo programado). None = programação desligada."""
    hs = horarios()
    if not hs:
        return None
    momento = momento or agora()
    ocupados = {a["quando"] for a in estado.agendados()}
    for d in range(0, 30 * intervalo_dias()):
        dia = (momento + timedelta(days=d)).date()
        if not dia_de_postar(dia):
            continue
        for h in hs:
            hh, mm = map(int, h.split(":"))
            quando = datetime(dia.year, dia.month, dia.day, hh, mm, tzinfo=FUSO)
            if quando > momento + ANTECEDENCIA and quando.isoformat() not in ocupados:
                return quando
    return None


def formatar(quando: datetime) -> str:
    q = quando.astimezone(FUSO)
    hoje = agora().date()
    if q.date() == hoje:
        dia = "hoje"
    elif q.date() == hoje + timedelta(days=1):
        dia = "amanhã"
    else:
        dia = f"{DIAS[q.weekday()]} {q:%d/%m}"
    return f"{dia} às {q:%H:%M}"


def vencidos(momento: datetime | None = None) -> list[dict]:
    momento = momento or agora()
    return [a for a in estado.agendados() if datetime.fromisoformat(a["quando"]) <= momento]
