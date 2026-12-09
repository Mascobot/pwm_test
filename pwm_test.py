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
