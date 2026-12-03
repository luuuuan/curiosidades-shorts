@echo off
chcp 65001 >nul
rem ============================================================================
rem  Faz cortes no seu PC (o YouTube bloqueia o download pelo servidor do GitHub).
rem
rem  Dois cliques ............ pergunta o link (vazio = o robo procura um video CC)
rem  fazer_cortes.bat LINK ... corta esse video, sem perguntar nada
rem  fazer_cortes.bat auto ... procura um video CC sozinho, sem perguntar nem pausar
rem                            (use este no Agendador de Tarefas do Windows)
rem ============================================================================
setlocal
cd /d "%~dp0"

set "LINK="
set "AUTO="
if not "%~1"=="" set "AUTO=1"
if /i not "%~1"=="auto" set "LINK=%~1"

if not exist ".env" (
    echo.
    echo FALTA O ARQUIVO .env nesta pasta. Veja o README, parte 3 "Testar no PC".
    echo.
    if not defined AUTO pause
    exit /b 1
)
findstr /b /c:"YT2_REFRESH_TOKEN=" .env >nul 2>nul || (
    echo AVISO: o .env nao tem YT2_REFRESH_TOKEN. O corte vai chegar no Telegram sem o
    echo botao do canal de cortes. Copie o mesmo valor do secret do GitHub pro .env.
    echo.
)

echo === Conferindo programas ===
set "FALTOU="
where ffmpeg >nul 2>nul || (echo Instalando FFmpeg... & winget install -e --id Gyan.FFmpeg --accept-source-agreements --accept-package-agreements & set "FALTOU=1")
where deno >nul 2>nul || (echo Instalando Deno... & winget install -e --id DenoLand.Deno --accept-source-agreements --accept-package-agreements & set "FALTOU=1")
if defined FALTOU (
    echo.
    echo Programas instalados. FECHE esta janela e rode o fazer_cortes.bat de novo.
    if not defined AUTO pause
    exit /b 1
)

echo === Conferindo bibliotecas ===
py -m pip install -q --disable-pip-version-check --no-warn-script-location -r requirements.txt faster-whisper

echo === Atualizando a memoria do robo (branch estado) ===
if not exist "estado\.git" (
    if exist "estado" (
        echo A pasta "estado" existe mas nao esta ligada ao branch estado.
        echo Apague ou renomeie a pasta "estado" e rode de novo.
        if not defined AUTO pause
        exit /b 1
    )
    git fetch -q origin estado
    git worktree add -q estado estado || (
        echo Nao consegui baixar o branch estado.
        if not defined AUTO pause
        exit /b 1
    )
)
git -C estado pull -q --rebase

if not defined AUTO (
    echo.
    set /p "LINK=Cole o link do YouTube (ou deixe vazio pro robo procurar um video CC) e aperte Enter: "
)
echo.
py main.py cortes "%LINK%"
if errorlevel 1 (
    echo.
    echo DEU ERRO nos cortes - veja a mensagem acima.
    if not defined AUTO pause
    exit /b 1
)

echo.
echo === Salvando a memoria no GitHub ===
git -C estado add -A
git -C estado diff --cached --quiet || git -C estado commit -q -m "Robo: cortes feitos no PC"
git -C estado pull -q --rebase
git -C estado push -q || echo AVISO: nao consegui enviar pro GitHub. Rode de novo mais tarde.
echo Pronto! Os cortes foram pro Telegram.
if not defined AUTO pause
exit /b 0
