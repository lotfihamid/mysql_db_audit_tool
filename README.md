# MySQL / MariaDB & Galera Cluster Interactive Audit & Side-by-Side Comparison Tool

A production-grade Python tool for auditing, verifying, and comparing MySQL/MariaDB databases and **Galera Clusters** post-restore or across environments.

---

## 🌟 Key Features

1. **Galera Cluster Health & Status Audit**
   - Automatically detects Galera Cluster topology.
   - Audits cluster operational parameters (`wsrep_cluster_size`, `wsrep_cluster_status`, `wsrep_local_state_comment`, `wsrep_ready`, `wsrep_connected`).
   - Flags non-primary cluster states or desynchronized nodes during post-restore validation.

2. **Side-by-Side Object & Data Integrity Comparison**
   - **Granular Object Auditing**: Audits Tables, Views, Stored Procedures, Functions, Triggers, and Scheduled Events.
   - **Row-Count & Checksum Validation**: Computes exact `COUNT(*)` and `CHECKSUM TABLE` for every base table.
   - **Side-by-Side Output**: Presents differences side-by-side in console, HTML, Excel, and JSON formats.

3. **Flexible Interactive Modes & Performance Optimization**
   - **Interactive Prompting**: Accepts connection details, file paths, and options via step-by-step CLI prompts.
   - **Performance Modes**:
     - **Deep Inspection**: Runs exact `COUNT(*)` and `CHECKSUM TABLE` queries.
     - **Quick Count**: Uses `information_schema.TABLES` statistics for massive multiterabyte databases.
   - **Detail Level Selection**: Choose between **Granular Side-by-Side Inspection** (itemized breakdown) or **High-Level Summary** (overall mismatch overview).

4. **Multi-Format Export Options**
   - **HTML Report**: Responsive, clean side-by-side visual dashboard with status badges and error logs.
   - **Excel Workbook (`.xlsx`)**: Multi-tab formatted spreadsheet (`Galera Cluster`, `Table Side-by-Side`, `Database Overview`).
   - **JSON File**: Machine-readable structured audit data for automation pipelines.

---

## 📋 Prerequisites & Installation

### Requirements
- Python 3.8+
- MySQL 5.7+ / MariaDB 10.3+ / Galera Cluster

### Install Dependencies
```bash
pip install pymysql openpyxl
```
*(Optional alternative database driver: `pip install mysql-connector-python`)*

---

## 🚀 How to Run

Launch the interactive CLI tool:

```bash
python3 mysql_db_audit_tool_v3.py
```

---

## 🛠️ Main Menu Options

### Option 1: Audit Single Database / Galera Host (Export JSON)
Connects to a single MySQL/MariaDB instance or Galera node, collects metadata for all databases, Galera status, tables, checksums, and routines, and exports the audit snapshot to a JSON file.

### Option 2: Compare Two Existing JSON Audit Files
Reads two previously generated JSON audit files (`source_audit.json` vs `restored_audit.json`), performs side-by-side evaluation, and exports comparison reports in your chosen format (HTML, Excel, JSON).

### Option 3: Full Interactive Execution (Recommended)
Performs end-to-end verification in one smooth workflow:
1. Prompts for Source host connection details & audits source.
2. Prompts for Restored host connection details & audits restored environment.
3. Asks for desired comparison detail level (Detailed vs Summary).
4. Runs side-by-side comparison and exports HTML, Excel, and JSON reports.

---

## 📊 Comparison Detail Levels

During comparison, you can choose between two inspection modes:

1. **Granular Side-by-Side Inspection (Detailed Mode)**
   - Itemizes every table name, engine type (Source vs Restored), row count (Source vs Restored), and checksum status side-by-side.
   - Details missing and extra views, procedures, functions, triggers, and events per database.

2. **High-Level Summary (Summary Mode)**
   - Displays a concise overview indicating whether each database passed or failed validation.
   - Shows total mismatch counters for fast decision-making.

---

## 📁 Sample Output Reports

### 1. Interactive Console Output
```text
=====================================================================================
          SIDE-BY-SIDE DATABASE & GALERA CLUSTER COMPARISON REPORT          
=====================================================================================

🌐 [Galera Cluster Status Side-by-Side]
Metric                         | Source Host            | Restored Host          | Status
----------------------------------------------------------------------------------------
wsrep_cluster_name             | galera_prod            | galera_prod            | ✅ MATCHED
wsrep_cluster_size             | 3                      | 3                      | ✅ MATCHED
wsrep_cluster_status           | Primary                | Primary                | ✅ MATCHED
wsrep_local_state_comment      | Synced                 | Synced                 | ✅ MATCHED

--- Database: `production_db` [MISMATCH] ---
  📊 Side-by-Side Objects Summary:
     ✅ Views       : Source=5    | Restored=5   
     ✅ Procedures  : Source=2    | Restored=2   
     ❌ Events      : Source=1    | Restored=0   
  📋 Side-by-Side Table Details:
     Table Name                   | Src Engine | Rst Engine | Src Rows   | Rst Rows   | Status
     ----------------------------------------------------------------------------------------
     customers                    | InnoDB     | InnoDB     | 10000      | 10000      | ✅ MATCHED
     orders                       | InnoDB     | InnoDB     | 250000     | 249990     | ❌ ROW_COUNT_MISMATCH
```

### 2. HTML Visual Dashboard (`.html`)
An interactive, styled HTML file suitable for management or QA sign-offs, featuring:
- Overall Pass/Fail badge and mismatch counters.
- Side-by-side Galera health matrix.
- Interactive database side-by-side table comparisons with colored status indicators.

### 3. Excel Workbook (`.xlsx`)
Includes 3 organized sheets:
- `Galera Cluster`: Side-by-side Galera cluster metrics.
- `Table Side-by-Side`: Row-by-row table breakdown (Engine, Row Count, Checksum, Issue Description).
- `Database Overview`: Database-level status and mismatch logs.

---

## 🛡️ Code Review & Security Assurance

- **Zero-Data Loss Audit**: All audit queries are read-only (`SHOW DATABASES`, `SHOW GLOBAL STATUS`, `SELECT COUNT(*)`, `CHECKSUM TABLE`).
- **SQL Injection Prevention**: Object and database names are sanitized and enclosed in backticks (`` `db`.`table` ``).
- **JSON Serialization Fix**: Native support for custom MySQL types (`Decimal`, `datetime`, `bytes`, `set`) preventing runtime exceptions.
- **Lazy Driver Loading**: Can parse and compare offline JSON audit files without requiring DB drivers to be installed.
