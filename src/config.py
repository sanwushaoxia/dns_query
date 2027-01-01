import argparse
import math


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def seconds(value):
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("expected a positive duration")
    return number


def options(parser, apply=False):
    parser.add_argument(
        "--workers", type=positive, default=8, help="Concurrent domains"
    )
    parser.add_argument("--dns-workers", type=positive, default=32)
    parser.add_argument("--probe-workers", type=positive, default=16)
    parser.add_argument(
        "--timeout", type=seconds, default=3, help="DNS request timeout"
    )
    parser.add_argument(
        "--budget", type=seconds, help="DNS collection time limit per domain in seconds"
    )
    parser.add_argument("--probe-timeout", type=seconds, default=2)
    parser.add_argument("--probes", type=positive, default=None)
    parser.add_argument(
        "--check", choices=["tcp", "tls", "https"], default="tls" if apply else None
    )
    modes = parser.add_mutually_exclusive_group()
    for flag in ("fast", "strict", "full"):
        modes.add_argument("--" + flag, action="store_true")
    cache = parser.add_mutually_exclusive_group()
    cache.add_argument("--no-cache", action="store_true")
    cache.add_argument("--refresh", action="store_true")
    parser.add_argument("--progress", action="store_true")
    parser.add_argument("--stats", action="store_true")
