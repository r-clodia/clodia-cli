"""`clodia packs` — manage an instance's packs without the web UI.

The same agent-server API the «Pack» page calls, admin only (the gateway's PDP
decides, on the signed token of the session):

  clodia packs                       installed packs: version, upstream, setup
  clodia packs import <zip|url>      import or update from a .zip or a URL
  clodia packs update <name>|--all   update from the declared upstream (+ setup)
  clodia packs check <name>          is a newer upstream version available?
  clodia packs report                declarations vs mounted backends, pending setup
  clodia packs mcp [name]            mounted MCP backends: operational or not

`--json` prints the server's answer as is, for scripts and agents.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
from typing import Any, Callable

import httpx

#: An import uploads the whole pack and the server unpacks, mounts and migrates
#: before it answers; an update also restarts every agent.
SLOW = httpx.Timeout(300, connect=15)


def _out(args: argparse.Namespace, data: Any, human: Callable[[Any], None]) -> None:
    if args.json:
        print(json.dumps(data, indent=2, ensure_ascii=False))
    else:
        human(data)


def _error(r: httpx.Response) -> None:
    """The server's own message, not a stack trace."""
    if r.is_success:
        return
    try:
        detail = r.json().get("error") or r.json().get("detail") or r.text
    except ValueError:
        detail = r.text
    if r.status_code in (401, 403):
        sys.exit(f"Non autorizzato ({r.status_code}): serve un admin dell'istanza. {str(detail)[:200]}")
    sys.exit(f"Errore {r.status_code}: {str(detail)[:400]}")


def _show_list(rows: list[dict]) -> None:
    for p in sorted(rows, key=lambda x: x.get("name", "")):
        flags = []
        if p.get("disabled"):
            flags.append("disattivato")
        if p.get("setup_pending"):
            flags.append("setup da fare" + (f": {p['setup_pending_reason']}" if p.get("setup_pending_reason") else ""))
        if p.get("has_upstream"):
            flags.append("upstream")
        print(f"{p.get('name', '?'):<24} {p.get('version') or '-':<10} {' · '.join(flags)}")


def cmd_list(args: argparse.Namespace, c: httpx.Client) -> None:
    r = c.get("/clodia/packs")
    _error(r)
    _out(args, r.json(), _show_list)


def _show_import(res: dict) -> None:
    """`{kind: pack, pack, version, agents, plugins}` or `{kind: packs, packs: [...]}`."""
    for one in (res.get("packs") if res.get("kind") == "packs" else [res]) or []:
        name = one.get("pack") or one.get("plugin") or one.get("name") or "?"
        print(f"Importato: {name} {one.get('version') or ''}".rstrip())
        agents = one.get("agents") or []
        plugins = [x.get("plugin") or x.get("name") if isinstance(x, dict) else x
                   for x in one.get("plugins") or []]
        if agents:
            print(f"  agenti: {', '.join(map(str, agents))}")
        if plugins:
            print(f"  plugin: {', '.join(map(str, plugins))}")
    if (res.get("pack_ops") or {}).get("scheduled"):
        print("  setup: riconciliazione avviata (controlla con: clodia packs report)")


def cmd_import(args: argparse.Namespace, c: httpx.Client) -> None:
    src = args.source
    if src.startswith(("http://", "https://")):
        r = c.post("/clodia/packs/import-url", json={"url": src}, timeout=SLOW)
    else:
        path = pathlib.Path(src).expanduser()
        if not path.is_file() or path.suffix.lower() != ".zip":
            sys.exit(f"Serve un file .zip o un URL: {src}")
        with path.open("rb") as f:
            r = c.post("/clodia/packs/import", files={"file": (path.name, f, "application/zip")},
                       timeout=SLOW)
    _error(r)
    _out(args, r.json(), _show_import)


def cmd_update(args: argparse.Namespace, c: httpx.Client) -> None:
    if args.all:
        r = c.post("/clodia/packs/update-all", timeout=SLOW)
    elif args.name:
        r = c.post(f"/clodia/packs/{args.name}/update", timeout=SLOW)
    else:
        sys.exit("Indica un pack o --all")
    _error(r)

    def human(res: dict) -> None:
        if args.all:
            for row in res.get("packs") or []:
                gaps = "; ".join(str(g.get("detail") or g) for g in row.get("setup_gaps") or [])
                state = "setup ok" if row.get("setup_done") else f"setup da fare{': ' + gaps if gaps else ''}"
                print(f"{row.get('name')}: {row.get('version') or '-'} — {state}")
            print(f"agenti riavviati: {res.get('agents_restarted', 0)}")
        else:
            print(f"Aggiornato {res.get('updated')} a {res.get('version')}; "
                  f"agenti riavviati: {res.get('agents_restarted', 0)}")
    _out(args, r.json(), human)


def cmd_check(args: argparse.Namespace, c: httpx.Client) -> None:
    r = c.post(f"/clodia/packs/{args.name}/check-update")
    _error(r)

    def human(res: dict) -> None:
        state = "aggiornamento disponibile" if res.get("update_available") else "aggiornato"
        print(f"{args.name}: installato {res.get('installed') or '-'}, upstream {res.get('remote') or '-'} — {state}")
    _out(args, r.json(), human)


def cmd_report(args: argparse.Namespace, c: httpx.Client) -> None:
    r = c.get("/clodia/pack-ops/report")
    _error(r)

    def human(res: dict) -> None:
        pending = [p for p in res.get("plugins") or [] if p.get("setup_pending") or p.get("pending")]
        print(f"Setup da fare: {len(pending)}")
        for p in pending:
            print(f"  {p.get('name')}: {p.get('reason') or p.get('setup_pending_reason') or ''}")
        drift = res.get("drift") or {}
        for key, val in drift.items():
            if val:
                print(f"{key}: {', '.join(map(str, val)) if isinstance(val, list) else val}")
    _out(args, r.json(), human)


def cmd_mcp(args: argparse.Namespace, c: httpx.Client) -> None:
    r = c.get("/tools")
    _error(r)
    rows = [t for t in r.json().get("connectors") or []
            if t.get("transport") or t.get("provider") == "mcp"]
    if args.name:
        rows = [t for t in rows if t.get("id") == args.name]
        if not rows:
            sys.exit(f"Nessun backend MCP montato con nome '{args.name}'")

    def human(items: list[dict]) -> None:
        for t in sorted(items, key=lambda x: x.get("id", "")):
            ok = t.get("operational")
            state = "ok" if ok else ("NON operativo" if ok is False else "?")
            issues = "; ".join(str(i.get("detail") or i.get("missing") or i) for i in t.get("issues") or [])
            print(f"{t.get('id', '?'):<24} {t.get('transport') or '-':<8} {state}{'  ' + issues if issues else ''}")
    _out(args, rows, human)
    if any(t.get("operational") is False for t in rows):
        sys.exit(1)


def add_parser(sub: argparse._SubParsersAction, client: Callable[[], httpx.Client]) -> None:
    pp = sub.add_parser("packs", help="gestisci i pack dell'istanza (admin)",
                        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    pp.add_argument("--json", action="store_true", help="stampa la risposta del server in JSON")
    ps = pp.add_subparsers(dest="packs_cmd")
    pp.set_defaults(func=lambda a: cmd_list(a, client()))

    def wire(name: str, fn: Callable, help_: str) -> argparse.ArgumentParser:
        x = ps.add_parser(name, help=help_)
        # SUPPRESS: unset here must not overwrite a `--json` given before the verb.
        x.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
        x.set_defaults(func=lambda a: fn(a, client()))
        return x

    wire("list", cmd_list, "pack installati")
    wire("import", cmd_import, "importa o aggiorna da .zip o URL").add_argument("source", help="file .zip o URL")
    u = wire("update", cmd_update, "aggiorna dall'upstream dichiarato")
    u.add_argument("name", nargs="?")
    u.add_argument("--all", action="store_true", help="tutti i pack con upstream (+ setup logico)")
    wire("check", cmd_check, "c'è una versione più recente?").add_argument("name")
    wire("report", cmd_report, "dichiarazioni vs backend montati, setup in sospeso")
    wire("mcp", cmd_mcp, "stato dei backend MCP montati (exit 1 se uno non è operativo)").add_argument(
        "name", nargs="?")
