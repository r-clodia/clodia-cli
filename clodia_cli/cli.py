"""clodia — client da terminale per un'istanza Clodia Agency in esecuzione.

Si collega all'agent-server (stessa API di webui/PWA): login PKI, lista agenti/
topic, e chat (DM) con streaming via polling. Non avvia una nuova Clodia: è un
client verso l'istanza già in esecuzione.
"""
from __future__ import annotations

import argparse
import getpass

import json
import os
import pathlib
import re
import sys
import time

import httpx

from . import packs as packs_cmd
from .auth import sign_token

SESSION_PATH = pathlib.Path.home() / ".clodia" / "session.json"
DEFAULT_HOST = os.environ.get("CLODIA_HOST", "http://localhost:7842")

_CHOICES_RE = re.compile(r"<!--\s*choices(?:-multi)?\s*=(.*?)-->", re.I | re.S)


def parse_choices(text: str) -> tuple[str, list[str]]:
    """Estrae il marcatore `<!-- choices=A,B,C -->` (o choices-multi): ritorna il
    testo ripulito + la lista di opzioni."""
    m = _CHOICES_RE.search(text or "")
    clean = _CHOICES_RE.sub("", text or "").strip()
    if not m:
        return clean, []
    items = [x.strip() for x in re.split(r"[,;|]", m.group(1)) if x.strip()]
    return clean, items


# ── sessione ────────────────────────────────────────────────────────────────
def _load() -> dict | None:
    try:
        s = json.loads(SESSION_PATH.read_text())
    except Exception:
        return None
    if s.get("token") and s.get("exp", 0) > time.time():
        return s
    # Token scaduto: se la masterkey è stata salvata ("ricordami"), ri-firma in
    # automatico senza richiederla. La masterkey resta solo in ~/.clodia (chmod 600).
    mk = s.get("masterkey")
    if mk and s.get("principal"):
        try:
            token, exp = sign_token(s["principal"], mk)
            s["token"] = token
            s["exp"] = exp
            _save(s)
            return s
        except Exception:
            return None
    return None


def _save(s: dict) -> None:
    SESSION_PATH.parent.mkdir(parents=True, exist_ok=True)
    SESSION_PATH.write_text(json.dumps(s))
    SESSION_PATH.chmod(0o600)


def _need() -> dict:
    s = _load()
    if not s:
        sys.exit("Non sei loggato. Esegui:  clodia login")
    return s


def _client(s: dict) -> httpx.Client:
    return httpx.Client(
        base_url=s["host"].rstrip("/"),
        headers={"Authorization": f"Bearer {s['token']}"},
        timeout=30,
    )


def _read_masterkey(args: argparse.Namespace) -> str:
    """From `--key-file`, from a pipe, or typed at a terminal. Never from an
    argument: it would end up in the shell history and in `ps`."""
    if args.key_file:
        path = pathlib.Path(args.key_file).expanduser()
        try:
            return path.read_text().strip()
        except OSError as e:
            sys.exit(f"Non riesco a leggere {path}: {e.strerror}")
    if not sys.stdin.isatty():
        return sys.stdin.read().strip()
    try:
        return getpass.getpass("Masterkey (recovery key, non viene mostrata): ").strip()
    except EOFError:
        sys.exit("Nessun terminale per digitare la masterkey: usa --key-file <file> "
                 "oppure passala da stdin (clodia login < file).")


# ── comandi ─────────────────────────────────────────────────────────────────
def cmd_login(args: argparse.Namespace) -> None:
    host = (args.host or DEFAULT_HOST).rstrip("/")
    mk = _read_masterkey(args)
    if not mk:
        sys.exit("Masterkey vuota.")
    probe, _ = sign_token("", mk, 600)
    print(f"Connessione a {host}…")
    with httpx.Client(base_url=host, timeout=30) as c:
        r = c.post("/clodia/whoami", json={"token": probe})
    if r.status_code == 401:
        sys.exit("Chiave non riconosciuta: nessun profilo corrisponde su questa istanza.")
    r.raise_for_status()
    principal = r.json().get("principal")
    token, exp = sign_token(principal, mk)
    sess = {"host": host, "principal": principal, "token": token, "exp": exp}
    # "Ricordami" (default): salva la masterkey in ~/.clodia/session.json (chmod 600)
    # per ri-firmare il token alla scadenza senza richiederla. --no-remember per
    # tenere solo il token effimero (la dovrai reinserire alla scadenza).
    if not args.no_remember:
        sess["masterkey"] = mk
        print("Masterkey salvata in ~/.clodia (chmod 600) per il re-login automatico — usa 'clodia logout' per rimuoverla.")
    _save(sess)
    print(f"Loggato come '{principal}' su {host}")


def cmd_logout(_args: argparse.Namespace) -> None:
    SESSION_PATH.unlink(missing_ok=True)
    print("Sessione rimossa.")


def cmd_whoami(_args: argparse.Namespace) -> None:
    s = _need()
    print(f"{s['principal']} @ {s['host']}")


def cmd_agents(_args: argparse.Namespace) -> None:
    s = _need()
    with _client(s) as c:
        agents = c.get("/api/agents").raise_for_status().json().get("agents", [])
    for a in agents:
        tag = a.get("type", "")
        print(f"  {a['name']:<14} {tag:<7} {a.get('display_name', '')}")


def cmd_topics(_args: argparse.Namespace) -> None:
    s = _need()
    with _client(s) as c:
        topics = c.get("/topics").raise_for_status().json()
    for t in topics:
        print(f"  [{t.get('tier', '?')}] {t.get('name')}  — {t.get('title', '')}")


def cmd_chat(args: argparse.Namespace) -> None:
    from rich.console import Console
    from rich.markdown import Markdown

    console = Console()
    s = _need()
    me = s["principal"]
    with _client(s) as c:
        dm = c.post("/clodia/dms", json={"with": args.agent}).raise_for_status().json()
        tier, name = dm["tier"], dm["name"]
        base = f"/clodia/channels/{tier}/{name}"

        def messages() -> list[dict]:
            return c.get(f"{base}/messages").raise_for_status().json().get("messages", [])

        seen = {m["id"] for m in messages()}
        pending: list[str] = []
        console.print(f"Chat con [bold]{args.agent}[/]  (Ctrl-D o /exit per uscire; "
                      "rispondi col numero alle scelte)\n")
        while True:
            try:
                text = input(f"{me} › ").strip()
            except EOFError:
                print()
                break
            if pending and text.isdigit() and 1 <= int(text) <= len(pending):
                text = pending[int(text) - 1]
                console.print(f"  → {text}")
            pending = []
            if not text:
                continue
            if text in ("/exit", "/quit"):
                break
            c.post(f"{base}/post", json={"content": text})
            # attesa risposta: spinner manuale main-thread (robusto in ogni terminale,
            # niente dipendenza dal Live di Rich) + polling ogni 1.5s
            new_msgs: list[dict] = []
            frames = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
            fi = 0
            start = time.time()
            last_poll = 0.0
            while time.time() - start < args.timeout:
                el = int(time.time() - start)
                sys.stdout.write(f"\r{frames[fi % len(frames)]} {args.agent} sta scrivendo… {el}s ")
                sys.stdout.flush()
                fi += 1
                if time.time() - last_poll >= 1.5:
                    last_poll = time.time()
                    for m in messages():
                        if m["id"] in seen:
                            continue
                        seen.add(m["id"])
                        if m["author"] != me:
                            new_msgs.append(m)
                    if new_msgs:
                        break
                time.sleep(0.2)
            sys.stdout.write("\r" + " " * 52 + "\r")
            sys.stdout.flush()
            if not new_msgs:
                console.print(f"[yellow](nessuna risposta entro {args.timeout}s — prova un "
                              "altro agente o controlla il provider)[/]\n")
                continue
            for m in new_msgs:
                clean, choices = parse_choices(m["text"])
                console.print(f"[bold cyan]{m['author']}[/] ›")
                console.print(Markdown(clean))
                if choices:
                    for i, ch in enumerate(choices, 1):
                        console.print(f"   [bold]{i}[/] {ch}")
                    pending = choices
                console.print()


def main() -> None:
    p = argparse.ArgumentParser(prog="clodia", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    pl = sub.add_parser("login", help="autentica con la masterkey")
    pl.add_argument("--no-remember", action="store_true",
                    help="non salvare la masterkey (la reinserirai alla scadenza del token)")
    pl.add_argument("--host", help=f"URL dell'istanza (default {DEFAULT_HOST})")
    pl.add_argument("--key-file", help="legge la masterkey da questo file (per agenti e shell senza terminale)")
    pl.set_defaults(func=cmd_login)
    sub.add_parser("logout", help="rimuove la sessione").set_defaults(func=cmd_logout)
    sub.add_parser("whoami", help="chi sei e dove").set_defaults(func=cmd_whoami)
    sub.add_parser("agents", help="lista agenti").set_defaults(func=cmd_agents)
    sub.add_parser("topics", help="lista topic visibili").set_defaults(func=cmd_topics)
    pc = sub.add_parser("chat", help="apri una chat (DM) con un agente")
    pc.add_argument("agent", help="nome dell'agente (es. clodia, ophelia)")
    pc.add_argument("--timeout", type=int, default=240, help="secondi di attesa risposta (default 240)")
    pc.set_defaults(func=cmd_chat)
    packs_cmd.add_parser(sub, lambda: _client(_need()))
    args = p.parse_args()
    try:
        args.func(args)
    except httpx.HTTPStatusError as e:
        sys.exit(f"Errore HTTP {e.response.status_code}: {e.response.text[:200]}")
    except httpx.ConnectError:
        host = getattr(args, "host", None) or (_load() or {}).get("host") or DEFAULT_HOST
        sys.exit(
            f"Impossibile connettersi a {host}.\n"
            "Verifica:  l'host è raggiungibile (es. curl <host>/health) e che al "
            "login tu abbia passato --host dell'istanza (default: localhost:7842)."
        )
    except httpx.TransportError as e:
        sys.exit(f"Errore di rete: {e}")
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
