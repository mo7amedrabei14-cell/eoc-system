"""Intelligence namespace schema.

The namespace is created *inside the host's existing database* (a schema in
PostgreSQL). Statements are idempotent, additive and versioned; nothing here
touches an operational table.

Flags are stored as integers so the same DDL works on PostgreSQL and SQLite
without a boolean dialect switch.
"""

from __future__ import annotations


def statements(adapter, namespace: str = "intelligence") -> list[str]:
    types = adapter.types()
    auto_pk = types["auto_pk"]
    ns = namespace
    dialect = adapter.dialect

    ddl: list[str] = []

    if dialect == "postgresql":
        # Skeleton for the least-privilege roles documented in
        # docs/11_database_permissions.md. Roles are created by the DBA, not by
        # the application.
        ddl.append(f"CREATE SCHEMA IF NOT EXISTS {adapter.quote(ns)}")

    ddl.extend(
        [
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}schema_version (
                version INTEGER PRIMARY KEY,
                applied_at {types['text']} NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}installations (
                installation_id {types['text']} PRIMARY KEY,
                host_key {types['text']} NOT NULL,
                display_name {types['text']},
                settings {types['text']},
                core_version {types['text']},
                created_at {types['text']} NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}source_configs (
                source_id {auto_pk},
                installation_id {types['text']} NOT NULL,
                kind {types['text']} NOT NULL,
                label {types['text']},
                config {types['text']},
                secret_blob {types['text']},
                mapping {types['text']},
                is_active INTEGER NOT NULL DEFAULT 0,
                connected_by {types['text']},
                created_at {types['text']} NOT NULL,
                updated_at {types['text']} NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}snapshots (
                snapshot_id {auto_pk},
                installation_id {types['text']} NOT NULL,
                source_id INTEGER,
                status {types['text']} NOT NULL,
                is_published INTEGER NOT NULL DEFAULT 0,
                started_at {types['text']} NOT NULL,
                completed_at {types['text']},
                published_at {types['text']},
                row_counts {types['text']},
                checksum {types['text']},
                error_code {types['text']},
                error_detail {types['text']},
                trigger_kind {types['text']},
                source_revision {types['text']},
                core_version {types['text']}
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}fact_tasks (
                snapshot_id INTEGER NOT NULL,
                task_row_id INTEGER NOT NULL,
                task_code {types['text']},
                date {types['text']},
                month_key {types['text']},
                month_raw {types['text']},
                branch {types['text']},
                level1 {types['text']},
                level2 {types['text']},
                level3 {types['text']},
                level4 {types['text']},
                level5 {types['text']},
                level6 {types['text']},
                task_detail {types['text']},
                volunteers {types['int']},
                non_volunteers {types['int']},
                participants {types['int']},
                indirect_beneficiaries {types['int']},
                notes_raw {types['text']},
                event_group {types['text']},
                extras {types['text']},
                raw {types['text']}
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}fact_services (
                snapshot_id INTEGER NOT NULL,
                service_record_id INTEGER NOT NULL,
                task_row_id INTEGER NOT NULL,
                task_code {types['text']},
                date {types['text']},
                month_key {types['text']},
                branch {types['text']},
                slot_index INTEGER NOT NULL,
                category_raw {types['text']},
                count_value {types['int']},
                raw {types['text']}
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}data_quality_findings (
                finding_id {auto_pk},
                snapshot_id INTEGER NOT NULL,
                code {types['text']} NOT NULL,
                severity {types['text']} NOT NULL,
                subject {types['text']},
                detail {types['text']},
                first_seen_at {types['text']} NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}source_fields (
                installation_id {types['text']} NOT NULL,
                field_id {types['text']} NOT NULL,
                header_raw {types['text']} NOT NULL,
                kind {types['text']} NOT NULL,
                status {types['text']} NOT NULL,
                reason {types['text']},
                rows_seen INTEGER NOT NULL DEFAULT 0,
                non_null INTEGER NOT NULL DEFAULT 0,
                distinct_count INTEGER NOT NULL DEFAULT 0,
                coverage {types['real']},
                discovered_at {types['text']} NOT NULL,
                updated_at {types['text']} NOT NULL,
                -- Owner-governed semantic metadata. A discovered column is not
                -- approved metadata until an Owner decides what it means.
                label_ar {types['text']},
                label_en {types['text']},
                role {types['text']},
                aggregation {types['text']},
                unit {types['text']},
                aliases {types['text']},
                review_note {types['text']},
                reviewed_by {types['text']},
                reviewed_at {types['text']},
                PRIMARY KEY (installation_id, field_id)
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}conversations (
                conversation_id {types['text']} PRIMARY KEY,
                installation_id {types['text']} NOT NULL,
                user_key {types['text']} NOT NULL,
                title {types['text']},
                created_at {types['text']} NOT NULL,
                updated_at {types['text']} NOT NULL,
                snapshot_id INTEGER
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}messages (
                message_id {auto_pk},
                conversation_id {types['text']} NOT NULL,
                role {types['text']} NOT NULL,
                content {types['text']},
                plan {types['text']},
                result {types['text']},
                status {types['text']},
                snapshot_id INTEGER,
                user_key {types['text']},
                created_at {types['text']} NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}audit_logs (
                audit_id {auto_pk},
                installation_id {types['text']} NOT NULL,
                user_key {types['text']},
                action {types['text']} NOT NULL,
                subject {types['text']},
                outcome {types['text']},
                detail {types['text']},
                core_version {types['text']},
                at {types['text']} NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}metric_overrides (
                installation_id {types['text']} NOT NULL,
                metric_id {types['text']} NOT NULL,
                is_enabled INTEGER NOT NULL DEFAULT 1,
                note {types['text']},
                updated_by {types['text']},
                updated_at {types['text']} NOT NULL,
                PRIMARY KEY (installation_id, metric_id)
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}approved_objects (
                object_id {auto_pk},
                installation_id {types['text']} NOT NULL,
                schema_name {types['text']} NOT NULL,
                object_name {types['text']} NOT NULL,
                object_type {types['text']} NOT NULL,
                columns {types['text']},
                is_approved INTEGER NOT NULL DEFAULT 0,
                approved_by {types['text']},
                approved_at {types['text']}
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}business_glossary (
                entry_id {types['text']} PRIMARY KEY,
                installation_id {types['text']} NOT NULL,
                source_dataset {types['text']} NOT NULL,
                canonical_dimension {types['text']} NOT NULL,
                canonical_value {types['text']} NOT NULL,
                canonical_phrase {types['text']} NOT NULL,
                aliases {types['text']} NOT NULL,
                language {types['text']} NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_by {types['text']} NOT NULL,
                created_at {types['text']} NOT NULL,
                modified_by {types['text']} NOT NULL,
                modified_at {types['text']} NOT NULL,
                approved_by {types['text']} NOT NULL,
                approved_at {types['text']} NOT NULL,
                revision INTEGER NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}business_glossary_revisions (
                revision_id {auto_pk},
                installation_id {types['text']} NOT NULL,
                entry_id {types['text']} NOT NULL,
                revision INTEGER NOT NULL,
                payload {types['text']} NOT NULL,
                modified_by {types['text']} NOT NULL,
                approved_by {types['text']} NOT NULL,
                created_at {types['text']} NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}rate_limits (
                installation_id {types['text']} NOT NULL,
                user_key {types['text']} NOT NULL,
                window_start {types['int']} NOT NULL,
                hits {types['int']} NOT NULL DEFAULT 0,
                PRIMARY KEY (installation_id, user_key, window_start)
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}sync_locks (
                installation_id {types['text']} PRIMARY KEY,
                owner {types['text']} NOT NULL,
                acquired_at {types['text']} NOT NULL,
                expires_at {types['text']} NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {adapter.namespace_prefix(ns)}oauth_states (
                state_hash {types['text']} PRIMARY KEY,
                installation_id {types['text']} NOT NULL,
                created_at {types['text']} NOT NULL,
                used_at {types['text']}
            )
            """,
        ]
    )

    # Portable indexes (IF NOT EXISTS works on both engines).
    for index_name, table, columns in (
        ("ix_fact_tasks_snap", "fact_tasks", "snapshot_id"),
        ("ix_fact_tasks_snap_branch", "fact_tasks", "snapshot_id, branch"),
        ("ix_fact_tasks_snap_month", "fact_tasks", "snapshot_id, month_key"),
        ("ix_fact_tasks_event", "fact_tasks", "snapshot_id, event_group"),
        ("ix_fact_services_snap", "fact_services", "snapshot_id"),
        ("ix_fact_services_snap_cat", "fact_services", "snapshot_id, category_raw"),
        (
            "ix_fact_services_snap_branch_category_count",
            "fact_services",
            "snapshot_id, branch, category_raw, count_value",
        ),
        ("ix_snapshots_pub", "snapshots", "installation_id, is_published"),
        ("ix_messages_conv", "messages", "conversation_id, created_at"),
        ("ix_findings_snap", "data_quality_findings", "snapshot_id"),
        ("ix_audit_at", "audit_logs", "installation_id, at"),
        ("ix_oauth_created", "oauth_states", "installation_id, created_at"),
        ("ix_business_glossary_scope", "business_glossary", "installation_id, is_active, source_dataset"),
        ("ix_business_glossary_revisions", "business_glossary_revisions", "installation_id, entry_id, revision"),
    ):
        ddl.append(
            f"CREATE INDEX IF NOT EXISTS {adapter.quote(index_name)} "
            f"ON {adapter.namespace_prefix(ns)}{adapter.quote(table)} ({columns})"
        )

    # Single-published-snapshot invariant, enforced by the database itself so a
    # concurrent publish can never leave two "current" snapshots behind.
    ddl.append(
        f"CREATE UNIQUE INDEX IF NOT EXISTS {adapter.quote('uq_snapshots_single_published')} "
        f"ON {adapter.namespace_prefix(ns)}{adapter.quote('snapshots')} (installation_id) "
        f"WHERE is_published = 1"
    )

    return ddl


FACT_COLUMNS = {
    "fact_tasks": [
        "snapshot_id", "task_row_id", "task_code", "date", "month_key", "month_raw", "branch",
        "level1", "level2", "level3", "level4", "level5", "level6", "task_detail",
        "volunteers", "non_volunteers", "participants", "indirect_beneficiaries",
        "notes_raw", "event_group", "extras", "raw",
    ],
    "fact_services": [
        "snapshot_id", "service_record_id", "task_row_id", "task_code", "date", "month_key",
        "branch", "slot_index", "category_raw", "count_value", "raw",
    ],
}
