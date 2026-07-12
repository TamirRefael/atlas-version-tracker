from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import select

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from Backend.app import create_app
from Backend.database import get_session
from Backend.models import PodVersionState, System
from Backend.services.pod_result_service import PodResultService
from Backend.services.timezone_service import utc_now


REGULAR_SYSTEM_COUNT = 22
POD_COUNT = 30
OPENSHIFT_SYSTEM_NAME = "OpenShift Cluster"


def build_regular_systems() -> list[dict]:
    systems = []
    for index in range(1, REGULAR_SYSTEM_COUNT + 1):
        version = f"1.{index}.0"
        systems.append({
            "system_name": f"System {index:02d}",
            "subsystem_name": f"server-{index:02d}",
            "connection_type": "MANUAL_VERSION",
            "manual_version": version,
            "latest_version": version,
            "description": "מערכת נתוני בדיקה מקומיים",
        })
    return systems


def build_pod_results() -> list[dict]:
    return [
        {
            "name": f"pod-{index:02d}",
            "type": "pod",
            "version": f"2.{(index - 1) // 10}.{index}",
            "status": "success",
            "message": "",
        }
        for index in range(1, POD_COUNT + 1)
    ]


def seed_local_test_data(app=None) -> dict[str, int]:
    app = app or create_app()
    with app.app_context():
        db = get_session()
        secret_service = app.extensions["atlas_secret_service"]
        existing_names = set(db.scalars(select(System.system_name)))

        created_systems = 0
        for values in build_regular_systems():
            if values["system_name"] in existing_names:
                continue
            db.add(System(
                port=22,
                ssl_verify=True,
                last_status="success",
                last_checked_at=utc_now(),
                is_active=True,
                **values,
            ))
            created_systems += 1

        openshift = db.scalar(
            select(System).where(
                System.system_name == OPENSHIFT_SYSTEM_NAME
            )
        )
        if openshift is None:
            openshift = System(
                system_name=OPENSHIFT_SYSTEM_NAME,
                subsystem_name="namespace-local-test",
                connection_type="OPENSHIFT_PODS",
                host="https://openshift.local.test",
                namespace="local-test",
                token=secret_service.encrypt("local-test-token"),
                command="cat /usr/src/app/package.json",
                parser_type="JSON:version",
                description="מערכת OpenShift לנתוני בדיקה מקומיים",
                port=22,
                ssl_verify=True,
                last_status="success",
                last_checked_at=utc_now(),
                is_active=True,
            )
            db.add(openshift)
            created_systems += 1
        db.flush()

        # replace_all=False: existing pods are updated in place and pods
        # created outside this seed are preserved.
        PodResultService.apply_results(
            db,
            openshift.id,
            build_pod_results(),
            replace_all=False,
        )
        db.commit()

        result = {
            "created_systems": created_systems,
            "systems": len(list(db.scalars(select(System)))),
            "openshift_pods": len(list(db.scalars(
                select(PodVersionState).where(
                    PodVersionState.system_id == openshift.id
                )
            ))),
        }
        print(
            "Atlas local test data loaded: "
            f"{result['created_systems']} new systems, "
            f"{result['systems']} systems total, "
            f"{result['openshift_pods']} pods on '{OPENSHIFT_SYSTEM_NAME}'."
        )
        return result


if __name__ == "__main__":
    seed_local_test_data()
