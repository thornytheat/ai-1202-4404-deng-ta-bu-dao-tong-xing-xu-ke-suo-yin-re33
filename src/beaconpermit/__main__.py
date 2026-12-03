import argparse
import json
import logging
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

from .desk import PermitDesk
from .fixtures import load_scenario, load_settings, stage_initial, walkthrough
from .server import Service, credentials
from .storage import Problem


def parser():
    root = argparse.ArgumentParser(prog='beaconpermit', description='灯塔步道通行许可索引')
    root.add_argument('--db', default=os.environ.get('SEARCH_DB', 'state/desk.sqlite3'))
    root.add_argument('--settings', type=Path)
    commands = root.add_subparsers(dest='command', required=True)
    demo = commands.add_parser('demo', help='run the local business walkthrough')
    demo.add_argument('--dirty', action='store_true', help='apply a second edition with late and invalid rows')
    serve = commands.add_parser('serve', help='run the HTTP JSON service')
    serve.add_argument('--host', default='127.0.0.1')
    serve.add_argument('--port', type=int, default=8000)
    serve.add_argument('--seed', action='store_true')
    commands.add_parser('seed', help='load the local business register into an empty database')
    commands.add_parser('versions', help='show scheduled and active editions')
    inquiry = commands.add_parser('permit', help='evaluate a permit request')
    inquiry.add_argument('text', nargs='?')
    inquiry.add_argument('--input', type=Path, help='request JSON file containing filters and an optional as-of epoch')
    inquiry.add_argument('--request-id')
    inquiry.add_argument('--actor', default='reader')
    receipt = commands.add_parser('receipt', help='read a decision while its original editions remain valid')
    receipt.add_argument('request_id')
    receipt.add_argument('--actor', default='reader')
    feedback = commands.add_parser('feedback', help='record an action about a presented result')
    feedback.add_argument('input', type=Path)
    feedback.add_argument('--actor', default='reader')
    passage = commands.add_parser('pass', help='issue a passage ticket against recommended leeward entrances')
    passage.add_argument('text', nargs='?')
    passage.add_argument('--input', type=Path, help='pass request JSON file')
    passage.add_argument('--pass-id')
    passage.add_argument('--party', type=int)
    passage.add_argument('--valid-for', type=int)
    passage.add_argument('--actor', default='reader')
    event = commands.add_parser('pass-event', help='record cancel, verify or depart for a passage ticket')
    event.add_argument('input', type=Path)
    event.add_argument('--actor', default='reader')
    status = commands.add_parser('pass-status', help='read the current state of a passage ticket')
    status.add_argument('pass_id')
    status.add_argument('--actor', default='reader')
    upload = commands.add_parser('load', help='apply a versioned operational document')
    upload.add_argument('operation', choices=('stage', 'publish', 'restore', 'lexicon', 'restrictions', 'observations'))
    upload.add_argument('input', type=Path)
    return root


def document(file):
    with file.open(encoding='utf-8') as handle:
        return json.load(handle)


def listen(engine, options):
    if options.seed:
        stage_initial(engine, load_scenario())
    logging.basicConfig(level=logging.INFO)
    machine, readers = credentials()
    with Service((options.host,options.port),engine,machine,readers) as endpoint:
        host, port = endpoint.server_address
        print(json.dumps(dict(service='beaconpermit',host=host,port=port,status='listening')),flush=True)
        try:
            endpoint.serve_forever()
        except KeyboardInterrupt:
            return


def command(args):
    config = load_settings(args.settings)
    if args.command == 'demo':
        with TemporaryDirectory(prefix='beaconpermit-') as parent:
            seed = PermitDesk(Path(parent)/'rehearsal.sqlite3',config)
            return walkthrough(seed,dirty=args.dirty)
    engine = PermitDesk(args.db,config)
    operations = {
        'seed':lambda: {'seeded':stage_initial(engine,load_scenario()),'editions':engine.editions()},
        'versions':engine.editions,
        'receipt':lambda: engine.receipt(args.actor,args.request_id),
        'feedback':lambda:engine.feedback(args.actor,document(args.input)),
        'pass-event':lambda:engine.pass_event(args.actor,document(args.input)),
        'pass-status':lambda:engine.pass_status(args.actor,args.pass_id),
        'load':lambda:engine.manage(args.operation,document(args.input)),
    }
    if args.command in operations:
        return operations[args.command]()
    if args.command == 'serve':
        return listen(engine,args)
    if args.command == 'pass':
        if args.input:
            return engine.issue_pass(args.actor,document(args.input))
        form = {'text':args.text,'pass_id':args.pass_id}
        if args.party is not None:
            form['party'] = args.party
        if args.valid_for is not None:
            form['valid_for'] = args.valid_for
        return engine.issue_pass(args.actor,form)
    record = document(args.input) if args.input else dict(text=args.text,request_id=args.request_id)
    return engine.search(record,args.actor)


def main():
    args = parser().parse_args()
    try:
        out = command(args)
        if out is not None:
            print(json.dumps(out, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    except (ValueError, OSError, sqlite3.Error) as error:
        print(json.dumps({'error': error.code if isinstance(error, Problem) else 'operation_failed',
                          'detail': str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
