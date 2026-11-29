import os
import platform
import sys
import time
from ui.colors import GREEN, CYAN, RED, ORANGE, YELLOW, MAGENTA, LINE

VERSION = "3.0"

_FRAME_COLOURS = (CYAN, MAGENTA, YELLOW, GREEN)


# Clear terminal screen (cross-platform)
def clear():
    if platform.system() == "Windows":
        os.system("cls")
    else:
        os.system("clear")


def _banner_lines(colour=GREEN):
    return [
        f"{colour}",
        "      88       d8888b.  db   dD",
        "      88       88  `8D  88 ,8P'",
        "      88       88888888 88,8P",
        "      88       88   88  88`8b",
        "      88       88  .8D  88 `88.",
        f"      Y88888P' Y8888P'  YP   YD   {ORANGE}V-{VERSION}",
        f"{LINE}",
        f" {GREEN}[{RED}●{GREEN}] TOOL OWNER   {CYAN}:{GREEN} @anythingpaid",
        f" {GREEN}[{RED}●{GREEN}] TOOL         {CYAN}:{GREEN} AUTO CREATE",
        f" {GREEN}[{RED}●{GREEN}] TOOL STATUS  {CYAN}:{GREEN} PAID",
        f"{LINE}",
    ]


# Display the tool banner with ASCII art logo and info
def logo():
    clear()
    lines = _banner_lines()
    try:
        if sys.stdout.isatty():
            for colour in _FRAME_COLOURS:
                for line in _banner_lines(colour):
                    print(line, flush=True)
                time.sleep(0.25)
                sys.stdout.write(f"\033[{len(lines)}A")
                sys.stdout.flush()
    except Exception:
        pass
    for line in lines:
        print(line, flush=True)
