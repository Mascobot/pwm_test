import time
from pathlib import Path

# GPIO, controller address, frequency (Hz), duty cycle (%)
CHANNELS = [
    ("GPIO3_C2", "febf0020", 1000, 0),
    ("GPIO1_A3", "fd8b0010", 1000, 0),
    ("GPIO4_C1", "febd0020", 1000, 0),
]

def write(path, value):
    try:
        path.write_text(str(value))
    except OSError as e:
        raise RuntimeError(f"{path} = {value}: {e}") from e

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
    active = []

    try:
        for gpio, address, hz, percent in CHANNELS:
            if hz <= 0 or not 0 <= percent <= 100:
                raise ValueError(f"Invalid settings for {gpio}")

            chip = find_chip(address)
            pwm = chip / "pwm0"

            if not pwm.exists():
                write(chip / "export", 0)

            for _ in range(100):
                if (pwm / "enable").exists():
                    break
                time.sleep(0.01)
            else:
                raise RuntimeError(f"Export timed out: {pwm}")

            period = round(1e9 / hz)
            duty = round(period * percent / 100)

            active.append(pwm)
            configure(pwm, period, duty)

            print(f"{gpio}: {hz} Hz, {percent}% duty, normal polarity")

        print("All PWM channels running. Ctrl+C to stop.")

        while True:
            time.sleep(1)

    except KeyboardInterrupt:
        print("\nStopping PWM outputs...")
    except Exception as e:
        print(f"Error: {e}")
    finally:
        for pwm in active:
            try:
                write(pwm / "duty_cycle", 0)
            except Exception as e:
                print(f"Cleanup error: {e}")

if __name__ == "__main__":
    main()
