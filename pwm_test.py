#!/usr/bin/env python3
"""Orange Pi 5 Ultra hardware PWM. Run as root; see --help."""
import argparse
import os
import re
import shutil
import time
from pathlib import Path

# Edit frequency (Hz) and duty cycle (%) independently here.
CHANNELS = {
    'PWM3 / GPIO3_C2': ('pwm14-m0', 'febf0020', 1000, 50),
    'PWM4 / GPIO1_A3': ('pwm1-m2',  'fd8b0010', 1000, 50),
    'PWM5 / GPIO4_C1': ('pwm6-m1',  'febd0020', 1000, 50),
}


def setup():
    env = Path('/boot/armbianEnv.txt')
    original = env.read_text()
    prefix_match = re.search(r'^overlay_prefix=(.*)$', original, re.M)
    prefix = prefix_match.group(1).strip() if prefix_match else 'rk3588'
    overlays = [item[0] for item in CHANNELS.values()]
    # Search active device-tree directory, not old installed kernels.
    tree = Path('/boot/dtb/rockchip/overlay')
    missing = [name for name in overlays if not (tree / f'{prefix}-{name}.dtbo').is_file()]
    if missing:
        raise RuntimeError(f'Missing overlays: {", ".join(missing)}. No boot settings changed. Check {tree}.')
    match = re.search(r'^overlays=(.*)$', original, re.M)
    existing = match.group(1).split() if match else []
    for name in overlays:
        controller = name.split('-')[0]
        conflicts = [x for x in existing if x.startswith(controller + '-') and x != name]
        if conflicts:
            raise RuntimeError(f'Conflicting overlays: {conflicts}. No boot settings changed.')
    line = 'overlays=' + ' '.join(dict.fromkeys(existing + overlays))
    updated = original[:match.start()] + line + original[match.end():] if match else original.rstrip() + '\n' + line + '\n'
    if not prefix_match:
        updated += '\noverlay_prefix=' + prefix + '\n'
    if updated != original:
        backup = env.with_name('armbianEnv.txt.pwm-backup')
        if not backup.exists():
            shutil.copy2(env, backup)
        env.write_text(updated)
        print(f'Boot configuration saved. Backup: {backup}')
    print('Reboot with sudo reboot, then run this script without --setup.')


def find_chip(address):
    for chip in Path('/sys/class/pwm').glob('pwmchip*'):
        if f'{address}.pwm' in chip.resolve().parts:
            return chip
    raise RuntimeError(f'PWM controller {address} not found. Run with --setup and reboot.')


def write(path, value):
    path.write_text(str(value))


def run():
    # Validate all settings and find all controllers before enabling outputs.
    targets = []
    for name, (_, address, hz, duty) in CHANNELS.items():
        if hz <= 0 or not 0 <= duty <= 100:
            raise ValueError(f'Invalid frequency or duty cycle: {name}')
        period = round(1_000_000_000 / hz)
        if period < 1:
            raise ValueError(f'Frequency too high: {name}')
        targets.append((name, find_chip(address), hz, duty, period))
    active = []
    try:
        for name, chip, hz, duty, period in targets:
            pwm = chip / 'pwm0'
            if not pwm.exists():
                write(chip / 'export', 0)
                for _ in range(100):
                    if (pwm / 'enable').exists():
                        break
                    time.sleep(0.01)
            active.append(pwm)
            write(pwm / 'enable', 0)
            write(pwm / 'duty_cycle', 0)
            write(pwm / 'period', period)
            write(pwm / 'duty_cycle', round(period * duty / 100))
            write(pwm / 'enable', 1)
            print(f'{name}: {hz} Hz, {duty}% duty ({chip.name})', flush=True)
        print('Running. Press Ctrl+C to disable all outputs.', flush=True)
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for pwm in active:
            try:
                write(pwm / 'duty_cycle', 0)
                write(pwm / 'enable', 0)
            except OSError as exc:
                print(f'Could not disable {pwm}: {exc}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--setup', action='store_true', help='Enable device-tree overlays for next boot')
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.exit(1, 'Run using sudo.\n')
    try:
        setup() if args.setup else run()
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f'Error: {exc}\n')


if __name__ == '__main__':
    main()
