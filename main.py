import argparse
import time

import pywintypes

from capture import SCREEN, WINDOW, WindowCapture, WindowClosed, describe_windows, find_window, make_dpi_aware, to_values
from screen import COLOUR, GRAY, Screen


def parse_args():
    parser = argparse.ArgumentParser(description="Mirror a game window into an Excel sheet.")
    parser.add_argument("--window", default="pcsx2", help="text in the window title or program name")
    parser.add_argument("--mode", choices=(COLOUR, GRAY), default=COLOUR)
    parser.add_argument("--width", type=int, default=64)
    parser.add_argument("--height", type=int, default=48)
    parser.add_argument("--pixel-size", type=int, default=8)
    parser.add_argument("--capture", choices=(WINDOW, SCREEN), default=WINDOW)
    parser.add_argument("--list", action="store_true", help="show open windows and exit")
    return parser.parse_args()


def show_windows():
    for program, title in describe_windows():
        print(f"{program:30} {title}")


def run(args):
    hwnd = find_window(args.window)
    if hwnd is None:
        raise SystemExit(f"No window matching {args.window!r}. Run with --list to see open windows.")
    capture = WindowCapture(hwnd, args.capture)
    screen = Screen(args.width, args.height, args.mode, args.pixel_size)
    print("Mirroring. Press Ctrl+C here to stop.")
    frames, started = 0, time.perf_counter()
    try:
        while True:
            image = capture.grab()
            if image is None:
                time.sleep(0.1)
                continue
            screen.draw(to_values(image, args.width, args.height, args.mode))
            frames += 1
            elapsed = time.perf_counter() - started
            if elapsed >= 1:
                print(f"\r{frames / elapsed:5.1f} fps", end="", flush=True)
                frames, started = 0, time.perf_counter()
    except KeyboardInterrupt:
        print("\nStopped.")
    except WindowClosed:
        print("\nThe game window was closed.")
    except pywintypes.com_error:
        print("\nExcel was closed.")
    finally:
        screen.close()


def main():
    args = parse_args()
    make_dpi_aware()
    if args.list:
        show_windows()
    else:
        run(args)


if __name__ == "__main__":
    main()
