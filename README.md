# clodia-cli

Client da **terminale** per un'istanza [Clodia Agency](https://github.com/r-clodia/clodia-platform) in esecuzione.
Si collega all'agent-server (la stessa API di webui e PWA): **non avvia una nuova Clodia**, è un client verso l'istanza già attiva. Tre frontend, un backend.

## Install
```bash
pipx install clodia-cli        # oppure: pip install clodia-cli
```

## Uso
```bash
clodia login --host https://my-instance:7842   # incolli la masterkey (resta locale)
clodia agents                                   # lista agenti
clodia topics                                   # topic visibili
clodia chat clodia                              # REPL di chat (DM) con un agente
```
Senza terminale interattivo (script, agenti): `clodia login --host … --key-file <file>` oppure
`clodia login --host … < file`. Mai come argomento, che finirebbe nella history e in `ps`.

La masterkey (recovery key, pkcs8 base64) **non lascia la macchina**: si firma solo
localmente un token `ckt1`; `/clodia/whoami` identifica il principal dalla firma.
La sessione è in `~/.clodia/session.json` (chmod 600). `CLODIA_HOST` imposta l'host di default.

## Pack (admin), senza la GUI
```bash
clodia packs                          # pack installati: versione, upstream, setup da fare
clodia packs import tomato-pack.zip   # importa/aggiorna da .zip (o da URL)
clodia packs update tomato            # aggiorna dall'upstream dichiarato (--all: tutti + setup)
clodia packs check tomato             # c'è una versione più recente?
clodia packs report                   # dichiarazioni vs backend montati, setup in sospeso
clodia packs mcp letterhead           # il backend MCP è operativo? (exit 1 se no)
```
Stessa API della pagina «Pack», solo per admin: decide il PDP del gateway sul token
firmato della sessione. `--json` stampa la risposta del server così com'è, per script e
agenti. Per un agente (es. Claude Code) basta una sessione salvata con `clodia login`
(«ricordami»): poi i comandi non chiedono più niente.

## Licenza

Copyright (C) 2026 Davide Carboni.
Apache-2.0.
