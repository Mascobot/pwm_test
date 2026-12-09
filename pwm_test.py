import time
from pathlib import Path

CHANNELS = {
    "PWM2": "febf0010",
    "PWM3": "febf0020",
    "PWM4": "fd8b0010",
}

pwms = {}
period = 1000000  # 1 kHz

def write(path, value):
    path.write_text(str(value))

try:
    for name, address in CHANNELS.items():
        chip = next(
            p for p in Path("/sys/class/pwm").glob("pwmchip*")
            if f"{address}.pwm" in p.resolve().parts
        )

        pwm = chip / "pwm0"

        if not pwm.exists():
            write(chip / "export", 0)
            time.sleep(0.1)

        pwms[name] = pwm

        if (pwm / "enable").read_text().strip() == "1":
            write(pwm / "enable", 0)

        write(pwm / "duty_cycle", 0) if int(
            (pwm / "duty_cycle").read_text()
        ) else None

        write(pwm / "period", period)
        write(pwm / "polarity", "normal")
        write(pwm / "enable", 1)

        print(f"{name}: {pwm.resolve()}")

    while True:
        for name, pwm in pwms.items():
            for percent in [0, 10, 50, 90, 100, 0]:
                write(pwm / "duty_cycle", period * percent // 100)
                print(f"{name}: {percent}%", flush=True)
                time.sleep(3)

except KeyboardInterrupt:
    pass
finally:
    for pwm in pwms.values():
        write(pwm / "duty_cycle", 0)
