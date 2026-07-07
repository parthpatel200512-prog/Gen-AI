import os
import re
import subprocess
from datetime import datetime
from dotenv import load_dotenv

# Load .env
env_path = os.path.join(os.path.dirname(__file__), "../nova-ai/.env")
if os.path.exists(env_path):
    load_dotenv(env_path)
else:
    load_dotenv()

def dump_database():
    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        raise ValueError("DATABASE_URL not found in environment")

    # Define output file path
    static_dir = os.path.join(os.path.dirname(__file__), "static")
    os.makedirs(static_dir, exist_ok=True)
    out_file = os.path.join(static_dir, "nova_ai_backup.sql")

    # Try pg_dump first
    match = re.match(r"postgresql://([^:]+):([^@]+)@([^:/]+):?(\d+)?/(.+)", db_url)
    if match:
        user = match.group(1)
        password = match.group(2)
        host = match.group(3)
        port = match.group(4) or "5432"
        db_name = match.group(5).split('?')[0]

        env = os.environ.copy()
        env["PGPASSWORD"] = password
        
        pg_dump_cmd = [
            "pg_dump",
            "-h", host,
            "-p", port,
            "-U", user,
            "-d", db_name,
            "-f", out_file,
            "--clean"
        ]
        try:
            print("Attempting pg_dump...")
            subprocess.run(pg_dump_cmd, env=env, check=True)
            print("pg_dump succeeded!")
            return out_file
        except Exception as e:
            print("pg_dump failed, falling back to SQLAlchemy export:", e)
            
    # Fallback to pure SQLAlchemy database exporter
    from app import app, db
    from sqlalchemy import text
    
    with app.app_context():
        conn = db.engine.connect()
        result = conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'"))
        tables = [row[0] for row in result]
        
        sql_lines = []
        sql_lines.append("-- Gen AI PostgreSQL Database Backup")
        sql_lines.append(f"-- Generated on: {datetime.utcnow().isoformat()}\n")
        sql_lines.append("SET statement_timeout = 0;")
        sql_lines.append("SET lock_timeout = 0;")
        sql_lines.append("SET client_encoding = 'UTF8';\n")
        sql_lines.append("SET CONSTRAINTS ALL DEFERRED;\n")
        
        for table in tables:
            # Skip system or metadata tables
            if table.startswith('_prisma') or table.startswith('alembic'):
                continue
                
            sql_lines.append(f"-- Dumping data for table {table}")
            
            # Query columns
            col_res = conn.execute(text(f"SELECT column_name, data_type FROM information_schema.columns WHERE table_name = '{table}' AND table_schema = 'public'"))
            cols = []
            col_types = {}
            for r in col_res:
                cols.append(r[0])
                col_types[r[0]] = r[1]
                
            if not cols:
                continue
                
            # Query rows using the specific column ordering
            col_select_str = ", ".join([f'"{c}"' for c in cols])
            rows_res = conn.execute(text(f"SELECT {col_select_str} FROM \"{table}\""))
            rows = [r for r in rows_res]
            
            if rows:
                col_names_str = ", ".join([f'"{c}"' for c in cols])
                for row in rows:
                    val_strings = []
                    for idx, val in enumerate(row):
                        col_name = cols[idx]
                        col_type = col_types[col_name]
                        if val is None:
                            val_strings.append("NULL")
                        elif isinstance(val, bool):
                            val_strings.append("true" if val else "false")
                        elif isinstance(val, (int, float)):
                            val_strings.append(str(val))
                        elif isinstance(val, datetime):
                            val_strings.append(f"'{val.isoformat()}'")
                        else:
                            escaped_str = str(val).replace("'", "''")
                            val_strings.append(f"'{escaped_str}'")
                            
                    vals_str = ", ".join(val_strings)
                    sql_lines.append(f"INSERT INTO \"{table}\" ({col_names_str}) VALUES ({vals_str}) ON CONFLICT DO NOTHING;")
            sql_lines.append("")
            
        with open(out_file, "w", encoding="utf-8") as f:
            f.write("\n".join(sql_lines))
            
        print("SQLAlchemy database dump succeeded!")
        return out_file

if __name__ == "__main__":
    dump_database()
