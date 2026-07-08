from __future__ import annotations

from Backend.routes.admin import admin_login, admin_logout
from Backend.routes.blueprint import api_bp
from Backend.routes.checks import (
    cached_check_results,
    check_one_system,
    finish_check_run,
    preview_checks,
    run_checks,
    run_multiple_process_checks,
    start_check_run,
)
from Backend.routes.comparisons import (
    VersionService,
    _comparison_current_overrides,
    _failed_check_status,
    _first_comparison_version,
    import_version_comparison,
    version_comparison,
)
from Backend.routes.history import list_history, list_runs
from Backend.routes.processes import (
    create_process,
    delete_process,
    duplicate_process,
    list_processes,
    update_process,
)
from Backend.routes.systems import (
    create_system,
    dashboard,
    delete_system,
    list_systems,
    update_manual_version,
    update_system,
)
from Backend.routes.utils import (
    CONNECTION_TYPES,
    SYSTEM_FIELDS,
    admin_required,
    clean_system_data,
    encrypt_new_secrets,
    get_systems,
    normalize_connection_fields,
    normalize_pod_names,
    normalize_system_ids,
    optional_text,
    parse_bool,
    resolve_check_scope,
    resolve_pod_selections,
    set_process_systems,
    validate_system,
)
