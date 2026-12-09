import time
import argparse
from pathlib import Path

CHANNELS = [
    ("PWM3", "GPIO3_C2", "febf0020"),
    ("PWM4", "GPIO1_A3", "fd8b0010"),
    ("PWM2", "GPIO3_B6", "febf0010"),
]

def write(path, value):
    path.write_text(str(value))

def read(path):
    return int(path.read_text().strip())

def find_chip(address):
    for chip in Path("/sys/class/pwm").glob("pwmchip*"):
        if f"{address}.pwm" in chip.resolve().parts:
            return chip
    raise RuntimeError(f"PWM controller {address} not found")

def configure(pwm, period, duty):
    if read(pwm / "enable"):
        write(pwm / "enable", 0)
    if read(pwm / "duty_cycle"):
        write(pwm / "duty_cycle", 0)

    write(pwm / "period", period)
    write(pwm / "polarity", "normal")
    write(pwm / "duty_cycle", duty)
    write(pwm / "enable", 1)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pwm3", type=float)
    parser.add_argument("pwm4", type=float)
    parser.add_argument("pwm2", type=float)
    parser.add_argument("--freq", type=float, default=1000)
    args = parser.parse_args()

    duties = [args.pwm3, args.pwm4, args.pwm2]

    if not all(0 <= d <= 100 for d in duties):
        parser.error("Duty cycles must be between 0 and 100")

    if not 0 < args.freq <= 1e9:
        parser.error("Invalid frequency")

    period = round(1e9 / args.freq)
    active = []

    try:
        for (name, gpio, address), percent in zip(CHANNELS, duties):
            chip = find_chip(address)
            pwm = chip / "pwm0"

            if not pwm.exists():
                write(chip / "export", 0)

            for _ in range(100):
                if (pwm / "enable").exists():
                    break
                time.sleep(0.01)
            else:
                raise RuntimeError(f"Export timed out: {name}")

            duty = round(period * percent / 100)
            active.append(pwm)
            configure(pwm, period, duty)

            print(f"{name} ({gpio}): {percent}% at {args.freq} Hz")

        print("Running. Press Ctrl+C to stop.")

        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        print("\nStopping all PWM outputs.")
    finally:
        for pwm in active:
            try:
                write(pwm / "duty_cycle", 0)
            except OSError as e:
                print(f"Cleanup error: {e}")

if __name__ == "__main__":
    main()
