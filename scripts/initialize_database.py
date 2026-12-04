"""Initialize the shared database safely during EC2 startup."""

import subprocess
import sys

import pymysql

from equipment.db import EquipmentStorage
from equipment.settings import ensure_settings


def main():
    settings = ensure_settings()

    # Create a separate connection to hold the initialization lock.
    connection = pymysql.connect(
        host=settings["MYSQL_HOST"],
        port=int(settings["MYSQL_PORT"]),
        user=settings["MYSQL_USER"],
        password=settings["MYSQL_PASSWORD"],
        database=settings["MYSQL_DATABASE"],
        autocommit=True,
    )

    lock_name = "equipment_database_initialization"

    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT GET_LOCK(%s, %s)",
                (lock_name, 300),
            )

            if cursor.fetchone()[0] != 1:
                raise RuntimeError("Could not acquire database lock")

            try:
                storage = EquipmentStorage.from_settings(settings)

                try:
                    initialized = storage.tables_exist()
                finally:
                    storage.close()

                if not initialized:
                    print("Initializing database.")

                    subprocess.run(
                        [sys.executable, "scripts/create_table.py"],
                        check=True,
                    )

                    subprocess.run(
                        [sys.executable, "scripts/seed.py"],
                        check=True,
                        stdin=subprocess.DEVNULL,
                    )
                else:
                    print("Database already initialized.")

            finally:
                cursor.execute(
                    "SELECT RELEASE_LOCK(%s)",
                    (lock_name,),
                )

    finally:
        connection.close()


if __name__ == "__main__":
    main()