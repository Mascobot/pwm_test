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
