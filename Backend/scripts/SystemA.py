from pathlib import Path
import re

from _atlas_script import run
from _output_parsers import parse_system_a_output


def check(values: dict) -> dict:
    base_path = Path(values.get("local_path") or r"C:\Program Files\SystemA")
    versions = [
        folder.name
        for folder in base_path.iterdir()
        if folder.is_dir() and re.fullmatch(r"\d+\.\d+\.\d+", folder.name)
    ]
    if not versions:
        raise ValueError(f"No version folders found in {base_path}")
    raw_output = (
        "SystemA Version: "
        + max(versions, key=lambda value: tuple(map(int, value.split("."))))
    )
    return {
        "versions": parse_system_a_output(raw_output),
        "raw_output": raw_output,
    }


if __name__ == "__main__":
    run(check)
