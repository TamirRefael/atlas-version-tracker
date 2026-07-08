import paramiko

from _atlas_script import run
from _output_parsers import parse_system_d1_output


def execute(values: dict, parser) -> dict:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(
            hostname=values["host"],
            username=values.get("username") or None,
            password=values.get("password") or None,
            timeout=10,
        )
        _stdin, stdout, stderr = client.exec_command(values["command"])
        output = stdout.read().decode("utf-8", errors="ignore")
        error = stderr.read().decode("utf-8", errors="ignore").strip()
        if error and not output:
            raise RuntimeError(error)
        return {
            "versions": parser(output),
            "raw_output": output,
        }
    finally:
        client.close()


def check(values: dict) -> dict:
    return execute(values, parse_system_d1_output)


if __name__ == "__main__":
    run(check)
