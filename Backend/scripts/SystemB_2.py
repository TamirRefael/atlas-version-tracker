from SystemB_1 import check as check_b1
from _atlas_script import run


def check(values: dict) -> str:
    values = dict(values)
    values["namespace"] = values.get("namespace") or "B_2"
    return check_b1(values)


if __name__ == "__main__":
    run(check)
