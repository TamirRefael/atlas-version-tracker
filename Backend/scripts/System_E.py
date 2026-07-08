import requests
import urllib3

from _atlas_script import run
from _output_parsers import parse_system_e_output

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


def check(values: dict) -> dict:
    targets = values.get("urls")
    if not isinstance(targets, dict):
        url = values.get("url")
        targets = {values.get("system_name") or "System_E": url} if url else {}
    if not targets:
        raise ValueError("URL is not configured")

    raw_lines = []
    for name, url in targets.items():
        try:
            response = requests.get(url, timeout=10, verify=False)
            lines = response.text.splitlines()
            build_line = lines[0]
            version = build_line.split('"')[3]
            raw_lines.append(f"{name}: {version}")
        except Exception as exc:
            raw_lines.append(f"{name}: Error - {exc}")

    raw_output = "\n".join(raw_lines)
    return {
        "versions": parse_system_e_output(raw_output),
        "raw_output": raw_output,
    }


if __name__ == "__main__":
    run(check)
