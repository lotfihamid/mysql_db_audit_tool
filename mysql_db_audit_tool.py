#!/usr/bin/env python3
"""
MySQL/MariaDB & Galera Cluster Interactive Audit & Side-by-Side Comparison Tool (v3.0)
A comprehensive tool for database audit, Galera status validation, backup verification, 
and side-by-side comparison with HTML, Excel, and JSON export capabilities.
"""

import sys
import os
import json
import getpass
import datetime
from decimal import Decimal

# Default system databases to exclude unless explicitly requested
EXCLUDE_DBS = {'information_schema', 'performance_schema', 'sys', 'mysql'}

DB_DRIVER = None

def get_db_driver():
    """Lazily loads and detects available MySQL Python driver."""
    global DB_DRIVER
    if DB_DRIVER is not None:
        return DB_DRIVER

    try:
        import pymysql
        DB_DRIVER = "pymysql"
    except ImportError:
        try:
            import mysql.connector
            DB_DRIVER = "mysql.connector"
        except ImportError:
            DB_DRIVER = "none"

    return DB_DRIVER


class CustomJSONEncoder(json.JSONEncoder):
    """Custom JSON encoder to handle MySQL-specific data types gracefully."""
    def default(self, obj):
        if isinstance(obj, (datetime.date, datetime.datetime)):
            return obj.isoformat()
        elif isinstance(obj, Decimal):
            return float(obj)
        elif isinstance(obj, bytes):
            return obj.decode('utf-8', errors='ignore')
        elif isinstance(obj, set):
            return sorted(list(obj))
        return super().default(obj)


def get_input(prompt, default=None, secret=False):
    """Utility function to get interactive user input with defaults and secret hiding."""
    if default is not None:
        formatted_prompt = f"{prompt} [{default}]: "
    else:
        formatted_prompt = f"{prompt}: "

    if secret:
        val = getpass.getpass(formatted_prompt)
    else:
        val = input(formatted_prompt).strip()

    if not val and default is not None:
        return default
    return val


def ask_quick_count():
    """Interactive prompt for choosing counting method based on database size."""
    print("\n--------------------------------------------------")
    print("❓ Select counting method based on database size:")
    print(" 1) Deep Inspection (Exact SELECT COUNT(*) & CHECKSUM TABLE - most accurate)")
    print(" 2) Quick Count (Estimate using information_schema - fast for huge databases)")
    choice = get_input("Please choose option (1 or 2)", default="1")
    return choice == "2"


def ask_detail_level():
    """Interactive prompt for selecting comparison detail level."""
    print("\n--------------------------------------------------")
    print("❓ Select comparison detail level:")
    print(" 1) Granular Side-by-Side Inspection (Detailed breakdown of every table, view, procedure & row count)")
    print(" 2) High-Level Summary (Overview of mismatch existence per database only)")
    choice = get_input("Please choose option (1 or 2)", default="1")
    return "detailed" if choice == "1" else "summary"


def connect_db(host, port, user, password):
    """Establishes database connection based on available driver."""
    driver = get_db_driver()
    if driver == "none":
        print("❌ Connection Error: Neither 'pymysql' nor 'mysql.connector' python packages are installed.")
        print("Please install one of them using: pip install pymysql")
        return None

    port = int(port)
    if driver == "pymysql":
        import pymysql
        return pymysql.connect(
            host=host, port=port, user=user, password=password,
            charset='utf8mb4', cursorclass=pymysql.cursors.DictCursor, connect_timeout=15
        )
    else:
        import mysql.connector
        return mysql.connector.connect(
            host=host, port=port, user=user, password=password,
            charset='utf8mb4', buffered=True, connection_timeout=15
        )


def execute_query(cursor, query, params=None):
    """Executes SQL queries with standardized dictionary output across drivers."""
    driver = get_db_driver()
    if driver == "pymysql":
        cursor.execute(query, params or ())
        return cursor.fetchall()
    else:
        cursor.execute(query, params or ())
        if cursor.description:
            columns = [col for col in cursor.description]
            rows = cursor.fetchall()
            return [dict(zip(columns, row)) for row in rows]
        return []


def get_galera_status(cursor):
    """Extracts and evaluates Galera Cluster operational metrics."""
    galera_info = {
        "is_galera": False,
        "status": {}
    }
    try:
        status_rows = execute_query(cursor, "SHOW GLOBAL STATUS LIKE 'wsrep_%';")
        status_dict = {row['Variable_name']: row['Value'] for row in status_rows}

        var_rows = execute_query(cursor, "SHOW GLOBAL VARIABLES LIKE 'wsrep_%';")
        var_dict = {row['Variable_name']: row['Value'] for row in var_rows}

        wsrep_on = var_dict.get('wsrep_on', 'OFF').upper()
        if wsrep_on in ['ON', '1'] or 'wsrep_cluster_size' in status_dict:
            galera_info["is_galera"] = True
            galera_info["status"] = {
                "wsrep_on": wsrep_on,
                "wsrep_cluster_name": var_dict.get('wsrep_cluster_name', 'N/A'),
                "wsrep_node_name": var_dict.get('wsrep_node_name', 'N/A'),
                "wsrep_cluster_size": status_dict.get('wsrep_cluster_size', 'N/A'),
                "wsrep_cluster_status": status_dict.get('wsrep_cluster_status', 'N/A'),
                "wsrep_local_state_comment": status_dict.get('wsrep_local_state_comment', 'N/A'),
                "wsrep_ready": status_dict.get('wsrep_ready', 'N/A'),
                "wsrep_connected": status_dict.get('wsrep_connected', 'N/A'),
                "wsrep_incoming_addresses": status_dict.get('wsrep_incoming_addresses', 'N/A'),
                "wsrep_provider_version": status_dict.get('wsrep_provider_version', 'N/A')
            }
    except Exception as e:
        galera_info["error"] = str(e)

    return galera_info


def collect_db_metadata(host, port, user, password, output_file, quick_count=False, include_system_dbs=False):
    """Audits database schema, objects, row counts, and checksums."""
    driver = get_db_driver()
    print(f"\n[*] Connecting to database {host}:{port} using driver '{driver}'...")
    try:
        conn = connect_db(host, port, user, password)
        if conn is None:
            return False
    except Exception as e:
        print(f"❌ Connection Error: {e}")
        return False

    report = {
        "metadata": {
            "host": host,
            "port": port,
            "timestamp": datetime.datetime.now().isoformat(),
            "quick_count": quick_count
        },
        "galera": {},
        "databases": {}
    }

    try:
        cursor = conn.cursor()

        # 1. Audit Galera status
        print("  📌 Auditing Galera Cluster status...")
        report["galera"] = get_galera_status(cursor)
        if report["galera"].get("is_galera"):
            g_stat = report["galera"]["status"]
            print(f"     [Galera Active] Cluster: '{g_stat.get('wsrep_cluster_name')}' | "
                  f"Node: '{g_stat.get('wsrep_node_name')}' | "
                  f"Size: {g_stat.get('wsrep_cluster_size')} | "
                  f"State: {g_stat.get('wsrep_local_state_comment')}")
        else:
            print("     [Standalone / Non-Galera Node]")

        # 2. Fetch Databases list
        all_db_rows = execute_query(cursor, "SHOW DATABASES;")
        all_dbs = [row['Database'] for row in all_db_rows]

        dbs = all_dbs if include_system_dbs else [db for db in all_dbs if db not in EXCLUDE_DBS]
        print(f"[i] Selected {len(dbs)} database(s) for auditing.")

        for db in sorted(dbs):
            print(f"  📌 Auditing Database: `{db}`...")
            db_data = {
                "tables": {},
                "views": [],
                "procedures": [],
                "functions": [],
                "triggers": [],
                "events": []
            }

            try:
                execute_query(cursor, f"USE `{db}`;")
            except Exception as e:
                print(f"     ⚠️ Error selecting database `{db}`: {e}")
                continue

            # Tables and Views
            tables_info = execute_query(cursor, """
                SELECT TABLE_NAME, TABLE_TYPE, ENGINE 
                FROM information_schema.TABLES 
                WHERE TABLE_SCHEMA = %s;
            """, (db,))

            for item in tables_info:
                tbl_name = item['TABLE_NAME']
                tbl_type = item['TABLE_TYPE']

                if tbl_type == 'VIEW':
                    db_data["views"].append(tbl_name)
                    continue

                row_count = 0
                checksum_val = None

                if quick_count:
                    res = execute_query(cursor, """
                        SELECT TABLE_ROWS FROM information_schema.TABLES 
                        WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s;
                    """, (db, tbl_name))
                    row_count = res['TABLE_ROWS'] if res and res['TABLE_ROWS'] is not None else 0
                else:
                    # Exact row count
                    try:
                        res = execute_query(cursor, f"SELECT COUNT(*) AS cnt FROM `{db}`.`{tbl_name}`;")
                        row_count = res['cnt']
                    except Exception as e:
                        row_count = f"Error: {str(e)}"

                    # Table Checksum calculation
                    try:
                        cs_res = execute_query(cursor, f"CHECKSUM TABLE `{db}`.`{tbl_name}`;")
                        checksum_val = cs_res.get('Checksum') if cs_res else None
                    except Exception:
                        checksum_val = None

                db_data["tables"][tbl_name] = {
                    "engine": item['ENGINE'] or 'N/A',
                    "row_count": row_count,
                    "checksum": checksum_val
                }

            # Stored Procedures and Functions
            routines = execute_query(cursor, """
                SELECT ROUTINE_NAME, ROUTINE_TYPE 
                FROM information_schema.ROUTINES 
                WHERE ROUTINE_SCHEMA = %s;
            """, (db,))
            for r in routines:
                if r['ROUTINE_TYPE'] == 'PROCEDURE':
                    db_data["procedures"].append(r['ROUTINE_NAME'])
                elif r['ROUTINE_TYPE'] == 'FUNCTION':
                    db_data["functions"].append(r['ROUTINE_NAME'])

            # Triggers
            triggers = execute_query(cursor, "SELECT TRIGGER_NAME FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA = %s;", (db,))
            db_data["triggers"] = [t['TRIGGER_NAME'] for t in triggers]

            # Events
            events = execute_query(cursor, "SELECT EVENT_NAME FROM information_schema.EVENTS WHERE EVENT_SCHEMA = %s;", (db,))
            db_data["events"] = [e['EVENT_NAME'] for e in events]

            # Sort object lists
            for key in ["views", "procedures", "functions", "triggers", "events"]:
                db_data[key].sort()

            report["databases"][db] = db_data

    finally:
        conn.close()

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False, cls=CustomJSONEncoder)

    print(f"\n✅ Audit metadata successfully saved to '{output_file}'.")
    return True


def compare_audits(source_file, restored_file, detail_level="detailed"):
    """
    Performs side-by-side comparison between Source and Restored audit files.
    """
    if not os.path.exists(source_file) or not os.path.exists(restored_file):
        print(f"❌ Error: Required audit file(s) not found: '{source_file}' or '{restored_file}'")
        return None

    with open(source_file, 'r', encoding='utf-8') as f:
        src = json.load(f)

    with open(restored_file, 'r', encoding='utf-8') as f:
        rst = json.load(f)

    src_dbs_dict = src.get("databases", src)
    rst_dbs_dict = rst.get("databases", rst)

    src_galera = src.get("galera", {})
    rst_galera = rst.get("galera", {})

    comparison_results = {
        "timestamp": datetime.datetime.now().isoformat(),
        "detail_level": detail_level,
        "summary": {
            "total_mismatches": 0,
            "galera_mismatches": 0,
            "db_mismatches": 0,
            "status": "PASSED"
        },
        "galera_comparison": [],
        "db_comparison": []
    }

    mismatches = 0

    print("\n" + "=" * 85)
    print("          SIDE-BY-SIDE DATABASE & GALERA CLUSTER COMPARISON REPORT          ")
    print("=" * 85)

    # 1. Galera Side-by-Side Comparison
    if src_galera.get("is_galera") or rst_galera.get("is_galera"):
        print("\n🌐 [Galera Cluster Status Side-by-Side]")
        g_src = src_galera.get("status", {})
        g_rst = rst_galera.get("status", {})

        metrics = [
            "wsrep_cluster_name", "wsrep_node_name", "wsrep_cluster_size",
            "wsrep_cluster_status", "wsrep_local_state_comment", "wsrep_ready", "wsrep_connected"
        ]

        print(f"{'Metric':<30} | {'Source Host':<22} | {'Restored Host':<22} | {'Status'}")
        print("-" * 88)

        for m in metrics:
            val_src = str(g_src.get(m, 'N/A'))
            val_rst = str(g_rst.get(m, 'N/A'))
            matched = (val_src == val_rst)

            warning = None
            if m == "wsrep_cluster_status" and val_rst != "Primary":
                warning = f"Restored node status is '{val_rst}' (Expected: Primary)"
            elif m == "wsrep_local_state_comment" and val_rst != "Synced":
                warning = f"Restored node state is '{val_rst}' (Expected: Synced)"

            status_text = "MATCHED" if matched and not warning else "MISMATCH"
            if warning:
                status_text += f" ({warning})"

            item = {
                "metric": m,
                "source": val_src,
                "restored": val_rst,
                "matched": matched,
                "warning": warning
            }
            comparison_results["galera_comparison"].append(item)

            if not matched or warning:
                print(f"{m:<30} | {val_src:<22} | {val_rst:<22} | ❌ {status_text}")
                if not matched:
                    mismatches += 1
                    comparison_results["summary"]["galera_mismatches"] += 1
            else:
                print(f"{m:<30} | {val_src:<22} | {val_rst:<22} | ✅ MATCHED")

    # 2. Database Objects & Table Side-by-Side Comparison
    src_dbs = set(src_dbs_dict.keys())
    rst_dbs = set(rst_dbs_dict.keys())
    all_dbs = sorted(list(src_dbs.union(rst_dbs)))

    missing_dbs = list(src_dbs - rst_dbs)
    extra_dbs = list(rst_dbs - src_dbs)

    if missing_dbs:
        print(f"\n❌ [MISSING DATABASES] Databases missing in restored host: {missing_dbs}")
        mismatches += len(missing_dbs)
    if extra_dbs:
        print(f"\n⚠️  [EXTRA DATABASES] Databases present only in restored host: {extra_dbs}")

    for db in all_dbs:
        db_res = {
            "database": db,
            "status": "MATCHED",
            "exists_in_source": db in src_dbs,
            "exists_in_restored": db in rst_dbs,
            "objects_comparison": {},
            "table_details": [],
            "issues": []
        }

        if not db_res["exists_in_source"]:
            db_res["status"] = "EXTRA_IN_RESTORED"
            db_res["issues"].append("Database exists only in restored host.")
            comparison_results["db_comparison"].append(db_res)
            continue
        if not db_res["exists_in_restored"]:
            db_res["status"] = "MISSING_IN_RESTORED"
            db_res["issues"].append("Database missing in restored host.")
            mismatches += 1
            comparison_results["db_comparison"].append(db_res)
            continue

        s_db = src_dbs_dict[db]
        r_db = rst_dbs_dict[db]

        # Non-table objects diff (Views, Procedures, Functions, Triggers, Events)
        obj_types = ["views", "procedures", "functions", "triggers", "events"]
        for ot in obj_types:
            s_objs = set(s_db.get(ot, []))
            r_objs = set(r_db.get(ot, []))

            missing_objs = sorted(list(s_objs - r_objs))
            extra_objs = sorted(list(r_objs - s_objs))
            matched_objs = (s_objs == r_objs)

            db_res["objects_comparison"][ot] = {
                "source_count": len(s_objs),
                "restored_count": len(r_objs),
                "matched": matched_objs,
                "missing": missing_objs,
                "extra": extra_objs
            }

            if not matched_objs:
                issue_msg = f"{ot.upper()} mismatch (Source: {len(s_objs)}, Restored: {len(r_objs)})"
                if missing_objs:
                    issue_msg += f" | Missing: {missing_objs}"
                if extra_objs:
                    issue_msg += f" | Extra: {extra_objs}"
                db_res["issues"].append(issue_msg)
                db_res["status"] = "MISMATCH"
                mismatches += 1

        # Tables Side-by-Side Comparison
        s_tables = s_db.get("tables", {})
        r_tables = r_db.get("tables", {})
        all_table_names = sorted(list(set(s_tables.keys()).union(set(r_tables.keys()))))

        for tbl in all_table_names:
            st = s_tables.get(tbl)
            rt = r_tables.get(tbl)

            tbl_info = {
                "table_name": tbl,
                "source_engine": st["engine"] if st else "N/A",
                "restored_engine": rt["engine"] if rt else "N/A",
                "source_rows": st["row_count"] if st else "MISSING",
                "restored_rows": rt["row_count"] if rt else "MISSING",
                "source_checksum": st["checksum"] if st else None,
                "restored_checksum": rt["checksum"] if rt else None,
                "status": "MATCHED",
                "issue": None
            }

            if not st:
                tbl_info["status"] = "EXTRA"
                tbl_info["issue"] = "Table exists only in restored host"
            elif not rt:
                tbl_info["status"] = "MISSING"
                tbl_info["issue"] = "Table missing in restored host"
                mismatches += 1
                db_res["status"] = "MISMATCH"
            elif st["row_count"] != rt["row_count"]:
                tbl_info["status"] = "ROW_COUNT_MISMATCH"
                tbl_info["issue"] = f"Row count mismatch (Source: {st['row_count']} vs Restored: {rt['row_count']})"
                mismatches += 1
                db_res["status"] = "MISMATCH"
            elif st.get("checksum") is not None and rt.get("checksum") is not None and st["checksum"] != rt["checksum"]:
                tbl_info["status"] = "CHECKSUM_MISMATCH"
                tbl_info["issue"] = f"Checksum mismatch (Source: {st['checksum']} vs Restored: {rt['checksum']})"
                mismatches += 1
                db_res["status"] = "MISMATCH"

            if tbl_info["issue"] and tbl_info["issue"] not in db_res["issues"]:
                db_res["issues"].append(f"Table `{tbl}`: {tbl_info['issue']}")

            db_res["table_details"].append(tbl_info)

        comparison_results["db_comparison"].append(db_res)

        # Console Output based on Detail Level
        print(f"\n--- Database: `{db}` [{db_res['status']}] ---")
        if detail_level == "detailed":
            print("  📊 Side-by-Side Objects Summary:")
            for ot in obj_types:
                o_comp = db_res["objects_comparison"][ot]
                st_icon = "✅" if o_comp["matched"] else "❌"
                print(f"     {st_icon} {ot.capitalize():<12}: Source={o_comp['source_count']:<4} | Restored={o_comp['restored_count']:<4}")

            print("  📋 Side-by-Side Table Details:")
            print(f"     {'Table Name':<28} | {'Src Engine':<10} | {'Rst Engine':<10} | {'Src Rows':<10} | {'Rst Rows':<10} | {'Status'}")
            print("     " + "-" * 88)

            for td in db_res["table_details"]:
                status_icon = "✅" if td["status"] == "MATCHED" else "❌"
                s_rows_str = str(td['source_rows'])
                r_rows_str = str(td['restored_rows'])
                print(f"     {td['table_name']:<28} | {td['source_engine']:<10} | {td['restored_engine']:<10} | {s_rows_str:<10} | {r_rows_str:<10} | {status_icon} {td['status']}")
        else:
            # Summary Level
            if db_res["status"] == "MATCHED":
                print("  ✅ All tables, rows, checksums, and schema objects match perfectly.")
            else:
                print(f"  ❌ Mismatches found ({len(db_res['issues'])} issues):")
                for issue in db_res["issues"][:5]:  # Limit console preview in summary mode
                    print(f"     - {issue}")
                if len(db_res["issues"]) > 5:
                    print(f"     ... and {len(db_res['issues']) - 5} more issue(s).")

    comparison_results["summary"]["total_mismatches"] = mismatches
    comparison_results["summary"]["db_mismatches"] = mismatches - comparison_results["summary"]["galera_mismatches"]
    comparison_results["summary"]["status"] = "PASSED" if mismatches == 0 else "FAILED"

    print("\n" + "=" * 85)
    if mismatches == 0:
        print("🎉 RESULT: SUCCESS! All databases, tables, rows, checksums, and Galera parameters match perfectly.")
    else:
        print(f"🚨 RESULT: COMPLETED WITH ISSUES! Found {mismatches} mismatch(es) between source and restored hosts.")
    print("=" * 85)

    return comparison_results


# ==========================================
# EXPORT MANAGERS (HTML, Excel, JSON)
# ==========================================

def export_to_json(comparison_data, filename="comparison_report.json"):
    """Saves comparison report in structured JSON format."""
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(comparison_data, f, indent=2, ensure_ascii=False, cls=CustomJSONEncoder)
    print(f"📄 JSON report saved to '{filename}'.")


def export_to_html(comparison_data, filename="comparison_report.html"):
    """Generates a responsive HTML report with side-by-side comparison tables."""
    summary = comparison_data["summary"]
    galera = comparison_data.get("galera_comparison", [])
    dbs = comparison_data.get("db_comparison", [])
    detail_level = comparison_data.get("detail_level", "detailed")

    status_color = "#28a745" if summary["status"] == "PASSED" else "#dc3545"

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Database & Galera Side-by-Side Audit Report</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; background-color: #f8f9fa; color: #212529; margin: 0; padding: 25px; }}
        .container {{ max-width: 1280px; margin: 0 auto; background: #ffffff; border-radius: 10px; padding: 30px; box-shadow: 0 4px 12px rgba(0,0,0,0.08); }}
        h1 {{ color: #1a252f; border-bottom: 2px solid #e9ecef; padding-bottom: 12px; margin-top: 0; text-align: center; }}
        h2 {{ color: #2c3e50; margin-top: 30px; margin-bottom: 15px; font-size: 1.4rem; border-left: 4px solid #3498db; padding-left: 10px; }}
        .badge {{ display: inline-block; padding: 6px 16px; font-weight: 700; color: #fff; border-radius: 20px; font-size: 14px; text-transform: uppercase; }}
        .badge-passed {{ background-color: #28a745; }}
        .badge-failed {{ background-color: #dc3545; }}
        .summary-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 15px; margin: 25px 0; }}
        .card {{ background: #f1f4f8; padding: 20px; border-radius: 8px; text-align: center; border: 1px solid #e2e8f0; }}
        .card h4 {{ margin: 0 0 8px 0; color: #64748b; font-size: 13px; text-transform: uppercase; letter-spacing: 0.5px; }}
        .card p {{ margin: 0; font-size: 24px; font-weight: 800; color: #0f172a; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 10px; margin-bottom: 25px; font-size: 14px; }}
        th, td {{ border: 1px solid #cbd5e1; padding: 10px 14px; text-align: left; }}
        th {{ background-color: #1e293b; color: #ffffff; font-weight: 600; text-transform: uppercase; font-size: 12px; letter-spacing: 0.5px; }}
        tr:nth-child(even) {{ background-color: #f8fafc; }}
        tr:hover {{ background-color: #f1f5f9; }}
        .status-ok {{ color: #16a34a; font-weight: 700; }}
        .status-err {{ color: #dc2626; font-weight: 700; }}
        .status-warn {{ color: #d97706; font-weight: 700; }}
        .issue-list {{ margin: 0; padding-left: 20px; color: #dc2626; font-size: 13px; }}
        .footer {{ margin-top: 40px; text-align: center; font-size: 12px; color: #94a3b8; border-top: 1px solid #e2e8f0; padding-top: 15px; }}
        .tag-source {{ background-color: #e0f2fe; color: #0369a1; padding: 2px 6px; border-radius: 4px; font-family: monospace; }}
        .tag-restored {{ background-color: #fef3c7; color: #b45309; padding: 2px 6px; border-radius: 4px; font-family: monospace; }}
    </style>
</head>
<body>
    <div class="container">
        <h1>🔍 Database & Galera Cluster Audit Report</h1>
        <p style="text-align:center; color: #64748b; margin-top: -5px;">Generated on: <code>{comparison_data.get('timestamp', 'N/A')}</code> | Mode: <strong>{detail_level.upper()}</strong></p>
        
        <div class="summary-grid">
            <div class="card">
                <h4>Overall Status</h4>
                <span class="badge badge-{'passed' if summary['status']=='PASSED' else 'failed'}">{summary['status']}</span>
            </div>
            <div class="card">
                <h4>Total Mismatches</h4>
                <p style="color: {status_color};">{summary['total_mismatches']}</p>
            </div>
            <div class="card">
                <h4>Galera Mismatches</h4>
                <p>{summary['galera_mismatches']}</p>
            </div>
            <div class="card">
                <h4>Database Mismatches</h4>
                <p>{summary['db_mismatches']}</p>
            </div>
        </div>

        <h2>🌐 Galera Cluster Side-by-Side Status</h2>
        <table>
            <thead>
                <tr>
                    <th>Metric</th>
                    <th>Source Host</th>
                    <th>Restored Host</th>
                    <th>Status</th>
                </tr>
            </thead>
            <tbody>
    """

    if galera:
        for g in galera:
            st_class = "status-ok" if g["matched"] else "status-err"
            st_text = "✅ MATCHED" if g["matched"] else "❌ MISMATCH"
            if g.get("warning"):
                st_text += f" ({g['warning']})"
            html_content += f"""
                <tr>
                    <td><code>{g['metric']}</code></td>
                    <td><span class="tag-source">{g['source']}</span></td>
                    <td><span class="tag-restored">{g['restored']}</span></td>
                    <td class="{st_class}">{st_text}</td>
                </tr>
            """
    else:
        html_content += "<tr><td colspan='4' style='text-align:center;'>Galera metric data unavailable or standalone node.</td></tr>"

    html_content += """
            </tbody>
        </table>

        <h2>🗄️ Database Audit & Side-by-Side Comparison</h2>
    """

    for db in dbs:
        db_name = db["database"]
        db_status = db["status"]
        st_class = "status-ok" if db_status == "MATCHED" else "status-err"
        st_badge = "✅ MATCHED" if db_status == "MATCHED" else f"❌ {db_status}"

        html_content += f"""
        <div style="margin-bottom: 30px; border: 1px solid #e2e8f0; border-radius: 8px; padding: 20px;">
            <div style="display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #f1f5f9; padding-bottom: 10px; margin-bottom: 15px;">
                <h3 style="margin:0; color:#0f172a;">Database: <code>{db_name}</code></h3>
                <span class="{st_class}" style="font-size: 16px;">{st_badge}</span>
            </div>
        """

        if db["issues"]:
            html_content += "<strong>Detected Issues / Mismatches:</strong><ul class='issue-list'>"
            for issue in db["issues"]:
                html_content += f"<li>{issue}</li>"
            html_content += "</ul>"

        if detail_level == "detailed" and db.get("table_details"):
            html_content += """
            <h4 style="margin-top: 15px; margin-bottom: 10px; color: #334155;">Table Side-by-Side Details:</h4>
            <table>
                <thead>
                    <tr>
                        <th>Table Name</th>
                        <th>Src Engine</th>
                        <th>Rst Engine</th>
                        <th>Src Rows</th>
                        <th>Rst Rows</th>
                        <th>Src Checksum</th>
                        <th>Rst Checksum</th>
                        <th>Status</th>
                    </tr>
                </thead>
                <tbody>
            """
            for td in db["table_details"]:
                t_st_class = "status-ok" if td["status"] == "MATCHED" else "status-err"
                cs_src = td["source_checksum"] if td["source_checksum"] is not None else "N/A"
                cs_rst = td["restored_checksum"] if td["restored_checksum"] is not None else "N/A"

                html_content += f"""
                    <tr>
                        <td><strong>{td['table_name']}</strong></td>
                        <td>{td['source_engine']}</td>
                        <td>{td['restored_engine']}</td>
                        <td>{td['source_rows']}</td>
                        <td>{td['restored_rows']}</td>
                        <td><code>{cs_src}</code></td>
                        <td><code>{cs_rst}</code></td>
                        <td class="{t_st_class}">{td['status']}</td>
                    </tr>
                """
            html_content += "</tbody></table>"

        html_content += "</div>"

    html_content += """
        <div class="footer">
            Report generated by Interactive MySQL/MariaDB & Galera Cluster Audit Tool v3.0
        </div>
    </div>
</body>
</html>
    """

    with open(filename, "w", encoding="utf-8") as f:
        f.write(html_content)
    print(f"🌐 HTML report saved to '{filename}'.")


def export_to_excel(comparison_data, filename="comparison_report.xlsx"):
    """Generates Excel workbook with side-by-side tabs using openpyxl (CSV fallback)."""
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
    except ImportError:
        print("⚠️ Module 'openpyxl' is not installed. Exporting to CSV fallback...")
        csv_filename = filename.replace('.xlsx', '.csv')
        with open(csv_filename, 'w', encoding='utf-8-sig') as f:
            f.write("Category,Database/Metric,Source,Restored,Status,Details\n")
            for g in comparison_data.get("galera_comparison", []):
                st = "MATCHED" if g["matched"] else "MISMATCH"
                f.write(f"Galera,{g['metric']},{g['source']},{g['restored']},{st},{g.get('warning','')}\n")
            for db in comparison_data.get("db_comparison", []):
                for td in db.get("table_details", []):
                    f.write(f"Table,{db['database']}.{td['table_name']},{td['source_rows']},{td['restored_rows']},{td['status']},{td.get('issue','')}\n")
        print(f"📊 CSV fallback report saved to '{csv_filename}'.")
        return

    wb = openpyxl.Workbook()

    header_font = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    align_center = Alignment(horizontal="center", vertical="center")

    # Sheet 1: Galera Cluster
    ws_galera = wb.active
    ws_galera.title = "Galera Cluster"
    ws_galera.append(["Metric", "Source Host", "Restored Host", "Matched", "Notes / Warnings"])

    for col_idx in range(1, 6):
        cell = ws_galera.cell(row=1, column=col_idx)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = align_center

    for g in comparison_data.get("galera_comparison", []):
        matched_str = "YES" if g["matched"] else "NO"
        ws_galera.append([g["metric"], str(g["source"]), str(g["restored"]), matched_str, g.get("warning") or ""])

    # Sheet 2: Side-by-Side Tables Audit
    ws_tables = wb.create_sheet(title="Table Side-by-Side")
    ws_tables.append([
        "Database", "Table Name", "Src Engine", "Rst Engine", 
        "Src Rows", "Rst Rows", "Src Checksum", "Rst Checksum", "Status", "Issue Description"
    ])
    for col_idx in range(1, 11):
        cell = ws_tables.cell(row=1, column=col_idx)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = align_center

    for db in comparison_data.get("db_comparison", []):
        db_name = db["database"]
        for td in db.get("table_details", []):
            ws_tables.append([
                db_name,
                td["table_name"],
                td["source_engine"],
                td["restored_engine"],
                td["source_rows"],
                td["restored_rows"],
                str(td["source_checksum"]) if td["source_checksum"] is not None else "N/A",
                str(td["restored_checksum"]) if td["restored_checksum"] is not None else "N/A",
                td["status"],
                td.get("issue") or ""
            ])

    # Sheet 3: Database & Objects Overview
    ws_db = wb.create_sheet(title="Database Overview")
    ws_db.append(["Database Name", "Overall Status", "Issues Count", "Detailed Mismatch Log"])
    for col_idx in range(1, 5):
        cell = ws_db.cell(row=1, column=col_idx)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = align_center

    for db in comparison_data.get("db_comparison", []):
        issues_str = "\n".join(db["issues"]) if db["issues"] else "No issues"
        ws_db.append([db["database"], db["status"], len(db["issues"]), issues_str])

    wb.save(filename)
    print(f"📊 Excel workbook saved to '{filename}'.")


def export_reports_menu(comparison_data):
    """Interactive menu for selecting output export format."""
    if not comparison_data:
        return

    print("\n--------------------------------------------------")
    print("📥 Select export format(s) for the comparison report:")
    print(" 1) All Formats (HTML + Excel + JSON)")
    print(" 2) HTML Report Only")
    print(" 3) Excel Workbook Only (.xlsx)")
    print(" 4) JSON File Only")
    print(" 5) Skip Export (Console Output Only)")

    choice = get_input("Your choice", default="1")
    if choice == "5":
        return

    base_name = get_input("Base name for output files", default="db_comparison_report")

    if choice == "1":
        export_to_html(comparison_data, f"{base_name}.html")
        export_to_excel(comparison_data, f"{base_name}.xlsx")
        export_to_json(comparison_data, f"{base_name}.json")
    elif choice == "2":
        export_to_html(comparison_data, f"{base_name}.html")
    elif choice == "3":
        export_to_excel(comparison_data, f"{base_name}.xlsx")
    elif choice == "4":
        export_to_json(comparison_data, f"{base_name}.json")


# ==========================================
# MAIN INTERACTIVE MENU
# ==========================================

def main_menu():
    print("\n==================================================================")
    print("  MySQL/MariaDB & Galera Cluster Interactive Audit Tool (v3.0)  ")
    print("==================================================================")
    print("1) Audit single database/Galera host (Export JSON)")
    print("2) Compare two existing JSON audit files")
    print("3) Full Interactive Execution (Audit Source + Restored + Compare + Export)")
    print("4) Exit")

    choice = get_input("\nPlease select an option", default="3")

    if choice == "1":
        print("\n--- Target Host Database Credentials ---")
        host = get_input("Database Host IP/Domain", default="127.0.0.1")
        port = get_input("Database Port", default="3306")
        user = get_input("Username", default="root")
        password = get_input("Password", secret=True)
        output_file = get_input("Output JSON filename", default="db_audit.json")
        quick_count = ask_quick_count()

        collect_db_metadata(host, port, user, password, output_file, quick_count=quick_count)

    elif choice == "2":
        print("\n--- Compare Existing Audit Files ---")
        src_file = get_input("Source Audit JSON file path", default="source_audit.json")
        rst_file = get_input("Restored Audit JSON file path", default="restored_audit.json")
        detail_level = ask_detail_level()

        comp_data = compare_audits(src_file, rst_file, detail_level=detail_level)
        if comp_data:
            export_reports_menu(comp_data)

    elif choice == "3":
        quick_count = ask_quick_count()

        # 1. Source Database Credentials
        print("\n=== 1. Enter Source Database Credentials ===")
        src_host = get_input("Source Database Host", default="127.0.0.1")
        src_port = get_input("Port", default="3306")
        src_user = get_input("Username", default="root")
        src_pass = get_input("Password", secret=True)
        src_file = "source_audit_temp.json"

        success_src = collect_db_metadata(src_host, src_port, src_user, src_pass, src_file, quick_count=quick_count)
        if not success_src:
            print("❌ Execution aborted due to source connection failure.")
            return

        # 2. Restored Database Credentials
        print("\n=== 2. Enter Restored Database Credentials ===")
        rst_host = get_input("Restored Database Host", default="127.0.0.1")
        rst_port = get_input("Port", default="3306")
        rst_user = get_input("Username", default="root")
        rst_pass = get_input("Password", secret=True)
        rst_file = "restored_audit_temp.json"

        success_rst = collect_db_metadata(rst_host, rst_port, rst_user, rst_pass, rst_file, quick_count=quick_count)
        if not success_rst:
            print("❌ Execution aborted due to restored host connection failure.")
            return

        # 3. Select Detail Level and Compare
        detail_level = ask_detail_level()
        comp_data = compare_audits(src_file, rst_file, detail_level=detail_level)
        if comp_data:
            export_reports_menu(comp_data)

    elif choice == "4":
        print("Exiting tool. Goodbye!")
        sys.exit(0)
    else:
        print("⚠️ Invalid menu choice.")


if __name__ == "__main__":
    try:
        main_menu()
    except KeyboardInterrupt:
        print("\n\nExecution cancelled by user.")
