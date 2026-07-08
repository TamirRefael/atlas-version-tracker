from SystemD_1 import execute
from _atlas_script import run
from _output_parsers import parse_system_d2_output


def check(values: dict) -> dict:
    return execute(values, parse_system_d2_output)


if __name__ == "__main__":
    run(check)
