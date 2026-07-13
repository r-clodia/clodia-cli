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
La masterkey (recovery key, pkcs8 base64) **non lascia la macchina**: si firma solo
localmente un token `ckt1`; `/clodia/whoami` identifica il principal dalla firma.
La sessione è in `~/.clodia/session.json` (chmod 600). `CLODIA_HOST` imposta l'host di default.

## Licenza

Copyright (C) 2026 Davide Carboni.
Apache-2.0.
