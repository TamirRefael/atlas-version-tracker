from __future__ import annotations

import sys
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEMO_POD_RESULTS_PATH = PROJECT_ROOT / "instance" / "demo_pod_results.json"
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from Backend.app import create_app
from Backend.database import get_session
from Backend.models import (
    Process,
    PodVersionState,
    ProcessSystem,
    System,
    VersionCheckRun,
    VersionHistory,
)
from Backend.services.pod_result_service import PodResultService


DEMO_SYSTEMS = [
    {
        "system_name": "SystemA",
        "subsystem_name": "app-01",
        "connection_type": "LOCAL_FOLDER_VERSION",
        "local_path": r"C:\Program Files\SystemA",
        "description": "מערכת הדגמה המבוססת על תיקיות גרסה",
    },
    {
        "system_name": "SystemB_1",
        "subsystem_name": "namespace_B_1",
        "connection_type": "OPENSHIFT_PODS",
        "host": "https://openshift.demo.local",
        "namespace": "B_1",
        "token": "demo-token-b1",
        "command": "cat /usr/src/app/package.json",
        "parser_type": "JSON:version",
        "description": "סביבת OpenShift ראשונה",
    },
    {
        "system_name": "SystemB_2",
        "subsystem_name": "namespace_B_2",
        "connection_type": "OPENSHIFT_PODS",
        "host": "https://openshift.demo.local",
        "namespace": "B_2",
        "token": "demo-token-b2",
        "command": "cat /usr/src/app/package.json",
        "parser_type": "JSON:version",
        "description": "סביבת OpenShift שנייה",
    },
    {
        "system_name": "SystemC",
        "subsystem_name": "service-01",
        "connection_type": "SSH_COMMAND",
        "host": "10.0.0.20",
        "username": "demo",
        "password": "demo-password-c",
        "command": "app --version",
        "parser_type": "PLAIN",
        "description": "שירות הדגמה בחיבור SSH",
    },
    {
        "system_name": "SystemD",
        "subsystem_name": "db-01",
        "connection_type": "SSH_COMMAND",
        "host": "10.0.0.30",
        "username": "demo",
        "password": "demo-password-d",
        "command": "systemd-version",
        "parser_type": "PLAIN",
        "description": "מערכת הדגמה בחיבור SSH",
    },
    {
        "system_name": "Five",
        "subsystem_name": "web-01",
        "connection_type": "URL_VERSION",
        "url": "https://five.demo.local/version",
        "parser_type": "PLAIN",
        "description": "שירות הדגמה בחיבור URL",
    },
]

DEMO_PROCESSES = [
    (
        "בדיקת אינטגרציה יומית",
        ["SystemA", "SystemB_1", "SystemB_2", "SystemC", "SystemD", "Five"],
    ),
    ("בדיקות קבלה", ["SystemA", "SystemC", "Five"]),
    ("בדיקות רגרסיה", ["SystemB_1", "SystemB_2", "SystemD"]),
]

DEMO_CURRENT_RESULTS = {
    "Five": ("1.1.3", "success"),
    "SystemA": ("1.1.1", "success"),
    "SystemC": ("1.1.2", "success"),
    "SystemD": ("1.2.3", "success"),
    "SystemB_1": (None, "partial"),
    "SystemB_2": (None, "success"),
}

DEMO_POD_RESULTS = {
    "SystemB_1": [
        {
            "name": "orders-api-7f4c",
            "type": "pod",
            "version": "2.4.1",
            "status": "success",
            "message": "",
        },
        {
            "name": "orders-worker-5a21",
            "type": "pod",
            "version": "2.4.1",
            "status": "success",
            "message": "",
        },
        {
            "name": "orders-scheduler-91ab",
            "type": "pod",
            "version": None,
            "status": "failed",
            "message": "Demo timeout while reading package metadata",
        },
    ],
    "SystemB_2": [
        {
            "name": "catalog-api",
            "type": "pod",
            "version": "3.8.0",
            "status": "success",
            "message": "",
        },
        {
            "name": "catalog-search",
            "type": "pod",
            "version": "3.8.2",
            "status": "success",
            "message": "",
        },
        {
            "name": "catalog-admin",
            "type": "pod",
            "version": "3.7.9",
            "status": "success",
            "message": "",
        },
    ],
}

DEMO_PROCESS_POD_SELECTIONS = {
    "בדיקות רגרסיה": {
        "SystemB_1": ["orders-api-7f4c", "orders-worker-5a21"],
        "SystemB_2": ["catalog-api", "catalog-admin"],
    },
}


def seed_demo_data(app=None) -> dict[str, int]:
    app = app or create_app()
    with app.app_context():
        db = get_session()
        secret_service = app.extensions["atlas_secret_service"]
        systems_by_name = {
            system.system_name: system
            for system in db.scalars(select(System))
        }

        for values in DEMO_SYSTEMS:
            if values["system_name"] in systems_by_name:
                systems_by_name[
                    values["system_name"]
                ].subsystem_name = values["subsystem_name"]
                continue
            payload = {
                "port": 22,
                "ssl_verify": True,
                "last_status": "not_checked",
                "is_active": True,
                **values,
            }
            for field in ("password", "token"):
                if payload.get(field):
                    payload[field] = secret_service.encrypt(payload[field])
            system = System(**payload)
            db.add(system)
            systems_by_name[system.system_name] = system
        db.flush()

        processes_by_name = {
            process.process_name: process
            for process in db.scalars(select(Process))
        }
        for process_name, system_names in DEMO_PROCESSES:
            process = processes_by_name.get(process_name)
            if process is None:
                process = Process(
                    process_name=process_name,
                    description="תהליך הדגמה",
                    is_active=True,
                )
                db.add(process)
                db.flush()
                processes_by_name[process_name] = process
            ordered_systems = [systems_by_name[name] for name in system_names]
            process.systems = ordered_systems
            db.flush()
            links = db.scalars(
                select(ProcessSystem).where(
                    ProcessSystem.process_id == process.id
                )
            )
            order_by_id = {
                system.id: index for index, system in enumerate(ordered_systems)
            }
            for link in links:
                link.display_order = order_by_id[link.system_id]

        existing_demo_run = db.scalar(
            select(VersionCheckRun).where(
                VersionCheckRun.initiated_by == "demo-seed"
            )
        )
        if existing_demo_run is None:
            now = datetime.now(timezone.utc)
            for run_index, (process_name, system_names) in enumerate(DEMO_PROCESSES):
                process = processes_by_name[process_name]
                started = now - timedelta(days=run_index + 1, minutes=5)
                finished = started + timedelta(seconds=12)
                run = VersionCheckRun(
                    process_id=process.id,
                    started_at=started,
                    finished_at=finished,
                    status="success",
                    initiated_by="demo-seed",
                    notes="נתוני הדגמה",
                )
                db.add(run)
                db.flush()
                process.last_run_at = finished
                for system_index, system_name in enumerate(system_names):
                    system = systems_by_name[system_name]
                    if system.connection_type == "OPENSHIFT_PODS":
                        for pod in load_demo_pod_results().get(system_name, []):
                            db.add(VersionHistory(
                                system_id=system.id,
                                process_id=process.id,
                                execution_id=run.id,
                                previous_version=None,
                                new_version=pod.get("version"),
                                pod_name=pod.get("name"),
                                status=pod.get("status", "not_checked"),
                                is_changed=False,
                                message=pod.get("message", "נתוני הדגמה"),
                                checked_at=finished,
                                system_name_snapshot=system.system_name,
                                subsystem_snapshot=system.subsystem_name,
                                connection_type_snapshot=system.connection_type,
                                duration_ms=250 + system_index * 40,
                            ))
                        continue
                    previous = f"1.{run_index}.{system_index}"
                    current = f"1.{run_index}.{system_index + 1}"
                    system.latest_version = current
                    system.last_status = "success"
                    system.last_checked_at = finished
                    db.add(VersionHistory(
                        system_id=system.id,
                        process_id=process.id,
                        execution_id=run.id,
                        previous_version=previous,
                        new_version=current,
                        status="success",
                        is_changed=True,
                        message="נתוני הדגמה",
                        checked_at=finished,
                        system_name_snapshot=system.system_name,
                        subsystem_snapshot=system.subsystem_name,
                        connection_type_snapshot=system.connection_type,
                        duration_ms=250 + system_index * 40,
                    ))

        for system_name, (version, status) in DEMO_CURRENT_RESULTS.items():
            system = systems_by_name[system_name]
            system.latest_version = version
            system.last_status = status

        for system_name, pod_results in load_demo_pod_results().items():
            PodResultService.apply_results(
                db,
                systems_by_name[system_name].id,
                pod_results,
                replace_all=True,
            )
        for process_name in processes_by_name:
            selections = {
                systems_by_name[system_name].id: pod_names
                for system_name, pod_names in (
                    DEMO_PROCESS_POD_SELECTIONS.get(
                        process_name,
                        {},
                    )
                ).items()
            }
            PodResultService.replace_process_selections(
                db,
                processes_by_name[process_name].id,
                selections,
            )

        db.commit()
        result = {
            "systems": len(list(db.scalars(select(System)))),
            "processes": len(list(db.scalars(select(Process)))),
            "runs": len(list(db.scalars(select(VersionCheckRun)))),
            "history": len(list(db.scalars(select(VersionHistory)))),
            "pods": len(list(db.scalars(select(PodVersionState)))),
        }
        print(
            "Atlas demo data loaded: "
            f"{result['systems']} systems, {result['processes']} processes, "
            f"{result['runs']} runs."
        )
        return result


def load_demo_pod_results() -> dict[str, list[dict]]:
    if not DEMO_POD_RESULTS_PATH.is_file():
        return DEMO_POD_RESULTS
    with DEMO_POD_RESULTS_PATH.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise ValueError("instance/demo_pod_results.json must contain a JSON object")
    normalized: dict[str, list[dict]] = {}
    for system_name, pods in payload.items():
        if not isinstance(pods, list):
            raise ValueError(f"Demo Pod results for {system_name} must be a list")
        normalized[str(system_name)] = [
            pod for pod in pods
            if isinstance(pod, dict) and str(pod.get("name", "")).strip()
        ]
    return normalized


if __name__ == "__main__":
    seed_demo_data()
