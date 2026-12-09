#!/usr/bin/env python3
"""Orange Pi 5 Ultra hardware PWM. Run as root; see --help."""
import argparse
import os
import re
import shutil
import subprocess
import tempfile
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
    def get(key):
        match = re.search(rf'^{key}=(.*)$', original, re.M)
        return match.group(1).strip() if match else ''
    prefixes = (get('overlay_prefix') or 'rk3588').split()
    tree = Path('/boot/dtb/rockchip/overlay')
    base = Path('/boot/dtb') / get('fdtfile')
    if not base.is_file():
        raise RuntimeError(f'Base device tree not found: {base}')
    for tool in ('dtc', 'fdtoverlay', 'fdtget'):
        if not shutil.which(tool):
            raise RuntimeError('Install device-tree-compiler first: sudo apt install device-tree-compiler')
    existing = get('overlays').split()
    user_existing = get('user_overlays').split()
    overlays = [item[0] for item in CHANNELS.values()]
    for name in overlays:
        conflicts = [x for x in existing if x.startswith(name.split('-')[0] + '-') and x != name]
        if conflicts:
            raise RuntimeError(f'Conflicting overlays: {conflicts}. No boot settings changed.')
    def locate(name):
        return next((tree / f'{prefix}-{name}.dtbo' for prefix in prefixes
                     if (tree / f'{prefix}-{name}.dtbo').is_file()), None)
    def command(*args):
        result = subprocess.run([str(a) for a in args], capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or f'{args[0]} failed')
        return result.stdout.strip()
    def symbol(name):
        return command('fdtget', '-t', 's', base, '/__symbols__', name)
    custom_name = 'orangepi5-ultra-pwm6-m1'
    user_dir = Path('/boot/overlay-user')
    selected = list(existing)
    selected_user = list(user_existing)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        custom = None
        for name in overlays:
            if locate(name):
                if name not in selected:
                    selected.append(name)
            elif name == 'pwm6-m1':
                # GPIO4_C1 = bank 4, pin 17, mux function 11.
                symbol('pwm6')
                try:
                    symbol('pwm6m1_pins')
                    group = ''
                    ref = 'pwm6m1_pins'
                except RuntimeError:
                    symbol('pinctrl')
                    symbol('pcfg_pull_none')
                    group = """fragment@1 {
                        target = <&pinctrl>;
                        __overlay__ {
                            custom-pwm6 {
                                custom_pwm6m1: custom-pwm6m1-pins {
                                    rockchip,pins = <4 17 11 &pcfg_pull_none>;
                                };
                            };
                        };
                    };"""
                    ref = 'custom_pwm6m1'
                source = tmp / (custom_name + '.dts')
                source.write_text(f"""/dts-v1/;
/plugin/;
/ {{
    compatible = "rockchip,rk3588";
    fragment@0 {{
        target = <&pwm6>;
        __overlay__ {{
            status = "okay";
            pinctrl-names = "active";
            pinctrl-0 = <&{ref}>;
        }};
    }};
    {group}
}};
""")
                custom = tmp / (custom_name + '.dtbo')
                command('dtc', '-@', '-I', 'dts', '-O', 'dtb', '-o', custom, source)
                if custom_name not in selected_user:
                    selected_user.append(custom_name)
            else:
                raise RuntimeError(f'Missing overlay: {name}')
        # Test against the exact installed DTB before making any boot changes.
        test_overlays = []
        for name in selected:
            path = locate(name)
            if not path:
                raise RuntimeError(f'Existing overlay not found: {name}')
            test_overlays.append(path)
        for name in selected_user:
            path = custom if name == custom_name and custom else user_dir / (name + '.dtbo')
            if not path.is_file():
                raise RuntimeError(f'Existing user overlay not found: {name}')
            test_overlays.append(path)
        merged = tmp / 'merged.dtb'
        command('fdtoverlay', '-i', base, '-o', merged, *test_overlays)
        for controller in ('pwm14', 'pwm1', 'pwm6'):
            node = symbol(controller)
            if command('fdtget', '-t', 's', merged, node, 'status') != 'okay':
                raise RuntimeError(f'{controller} was not enabled in the merged device tree')
        pwm6_node = symbol('pwm6')
        if 'active' not in command('fdtget', '-t', 's', merged, pwm6_node, 'pinctrl-names').split():
            raise RuntimeError('PWM6 is missing the vendor driver active pinctrl state')
        updated = original
        for key, values in [('overlays', selected), ('user_overlays', selected_user)]:
            if not values:
                continue
            line = key + '=' + ' '.join(values)
            match = re.search(rf'^{key}=.*$', updated, re.M)
            updated = updated[:match.start()] + line + updated[match.end():] if match else updated.rstrip() + '\n' + line + '\n'
        backup = env.with_name('armbianEnv.txt.pwm-backup')
        if not backup.exists():
            shutil.copy2(env, backup)
        if custom:
            user_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(custom, user_dir / custom.name)
        env.write_text(updated)
        print(f'Device-tree merge validated. Boot configuration saved. Backup: {backup}')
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
