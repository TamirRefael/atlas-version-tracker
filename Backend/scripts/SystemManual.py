from _atlas_script import run


def check(values: dict) -> dict:
    version = str(values.get("manual_version") or "").strip()
    if not version:
        raise ValueError("Manual version is missing")
    return {
        "status": "sa",
        "version": version,
        "raw_output": f"Manual version: {version}",
        "message": "Manual version loaded from Atlas database",
        "connection_type": "MANUAL_VERSION",
    }


if __name__ == "__main__":
    run(check)
