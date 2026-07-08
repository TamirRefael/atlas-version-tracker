from kubernetes import client
from kubernetes.stream import stream

from _atlas_script import run
from _output_parsers import parse_pod_payload


def exec_in_pod(api, pod_name: str, namespace: str, command: list[str]) -> str:
    return stream(
        api.connect_get_namespaced_pod_exec,
        name=pod_name,
        namespace=namespace,
        command=command,
        stderr=True,
        stdin=False,
        stdout=True,
        tty=False,
    )


def get_package_json_version(
    api,
    pod_name: str,
    namespace: str,
) -> tuple[str | None, str]:
    try:
        content = exec_in_pod(
            api,
            pod_name,
            namespace,
            ["sh", "-c", "cat /usr/src/app/package.json"],
        )
        return parse_pod_payload(content), content
    except Exception:
        return None, ""


def get_pom_xml_version(
    api,
    pod_name: str,
    namespace: str,
) -> tuple[str | None, str]:
    try:
        content = exec_in_pod(
            api,
            pod_name,
            namespace,
            ["sh", "-c", "cat /pom.xml"],
        )
        return parse_pod_payload(content), content
    except Exception:
        return None, ""


def get_pod_version(
    api,
    pod_name: str,
    namespace: str,
) -> tuple[str | None, str | None, str]:
    version, raw_output = get_package_json_version(api, pod_name, namespace)
    if version:
        return version, "package.json", raw_output

    version, raw_output = get_pom_xml_version(api, pod_name, namespace)
    if version:
        return version, "pom.xml", raw_output
    return None, None, raw_output


def check(values: dict) -> dict:
    configuration = client.Configuration()
    configuration.host = values.get("host") or values.get("url")
    configuration.verify_ssl = False
    configuration.api_key = {"authorization": f"Bearer {values.get('token', '')}"}
    client.Configuration.set_default(configuration)
    api = client.CoreV1Api()
    namespace = values.get("namespace") or "B_1"
    selected_pods = values.get("selected_pods")
    selected = set(selected_pods) if selected_pods is not None else None
    pod_results = []
    raw_lines = []
    for pod in api.list_namespaced_pod(namespace=namespace).items:
        if selected is not None and pod.metadata.name not in selected:
            continue
        version, source, raw_output = get_pod_version(
            api,
            pod.metadata.name,
            namespace,
        )
        if version:
            pod_results.append({
                "name": pod.metadata.name,
                "type": "pod",
                "version": version,
                "status": "success",
                "message": "",
            })
            raw_lines.append(
                f"{pod.metadata.name} | {version} | {source}\n{raw_output}"
            )
        else:
            pod_results.append({
                "name": pod.metadata.name,
                "type": "pod",
                "version": None,
                "status": "failed",
                "message": "Version was not found in package.json or pom.xml",
            })
            raw_lines.append(f"{pod.metadata.name} | version not found")
    if not pod_results:
        raise ValueError(f"No selected pods found in namespace {namespace}")
    statuses = [pod["status"] for pod in pod_results]
    status = (
        "success"
        if all(value == "success" for value in statuses)
        else "failed"
        if all(value == "failed" for value in statuses)
        else "partial"
    )
    return {
        "status": status,
        "pod_results": pod_results,
        "raw_output": "\n".join(raw_lines),
    }


if __name__ == "__main__":
    run(check)
