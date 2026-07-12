import paramiko

from _atlas_script import run
from _output_parsers import parse_system_c_output


def check(values: dict) -> dict:
    host = values.get("host")
    command = values.get("command")
    if not host or not command:
        raise ValueError("Host and command are required")
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(
            hostname=host,
            username=values.get("username") or None,
            password=values.get("password") or None,
            timeout=10,
        )
        _stdin, stdout, stderr = client.exec_command(command)
        output = stdout.read().decode("utf-8", errors="ignore")
        error = stderr.read().decode("utf-8", errors="ignore").strip()
        if error and not output.strip():
            raise RuntimeError(error)
        return {
            "versions": parse_system_c_output(output),
            "raw_output": output,
        }
    finally:
        client.close()


if __name__ == "__main__":
    run(check)
