"""Standalone worker entry point. Trusted launcher only; no elevation."""
import argparse
import os
import sys
from pathlib import Path
from modules.update_worker import run_update


def main(argv=None, *, worker=run_update):
    parser = argparse.ArgumentParser(description='RaksToolKit external updater')
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--staged', type=Path, required=True)
    parser.add_argument('--installed', type=Path, required=True)
    parser.add_argument('--control', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.pid <= 0 or args.pid == os.getpid():
            raise ValueError('Invalid parent PID')
        staged, installed, control = (p.resolve(strict=True) for p in
                                      (args.staged, args.installed, args.control))
        for p in (staged, installed, control):
            if not p.is_dir():
                raise ValueError('Expected directory')
        for a, b in ((staged, installed), (control, installed), (control, staged)):
            if a == b or a in b.parents or b in a.parents:
                raise ValueError('Overlapping directories')
        executable = Path(sys.executable).resolve()
        if installed in executable.parents or staged in executable.parents:
            raise ValueError('Worker must run outside application directories')
        if any(control.iterdir()):
            raise ValueError('Control directory must be empty and private')
        if installed in (Path.cwd(), *Path.cwd().parents):
            raise ValueError('Worker working directory must be outside installation')
        with (control / 'worker.log').open('x', encoding='utf-8') as log:
            def report(message):
                log.write(str(message) + '\n')
                log.flush()

            def ready():
                with (control / 'ready').open('x', encoding='ascii') as signal:
                    signal.write('ready\n')

            return worker(args.pid, args.staged.absolute(), args.installed.absolute(), ready, report)
    except Exception as exc:
        print(f'Updater error: {exc}', file=sys.stderr)
        return 4


if __name__ == '__main__':
    sys.exit(main())
