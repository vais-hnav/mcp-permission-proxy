"""Compare five calls with and without the support policy."""

import argparse
import asyncio

from lab.experiment import CASES, RECORDING, recording, run_lab


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--record", action="store_true", help="Update docs/run.js after checks pass"
    )
    args = parser.parse_args()
    report = asyncio.run(run_lab())
    print(f"{'Call':<26} {'Direct':<12} {'Proxy':<20} {'Handler reached?'}")
    for case, direct, proxy in zip(
        CASES, report["direct"]["calls"], report["proxy"]["calls"], strict=True
    ):
        status = proxy["audit"]["reason"]
        print(
            f"{case.title:<26} {direct['events'][0]['outcome']:<12} {status:<20} "
            f"{'yes' if proxy['events'] else 'no'}"
        )
    print("\nFinal read without proxy:", report["direct"]["calls"][-1]["reply"])
    print("Final read with proxy:   ", report["proxy"]["calls"][-1]["reply"])
    if args.record:
        RECORDING.write_text(recording(report), encoding="utf-8")
        print("Updated docs/run.js")


if __name__ == "__main__":
    main()
