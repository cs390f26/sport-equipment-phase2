# Development Setup and Startup

This project uses separate development servers: Flask serves only the JSON API
and a small Python HTTP server serves the static UI. The app requires Python
3.12+ and a local MySQL server. The same code deploys to AWS. This page is the
laptop setup. The S3 website, load balancer, Auto Scaling group, and RDS
database are in [AWS deployment](deploy.md).

## Prerequisites

Before you start, make sure you have:

- Python 3.12 or newer
- `pip` for installing Python packages
- A local MySQL server available
- A terminal with access to the repository root

The project declares its Python requirement in `setup.py` and its runtime packages in `requirements.txt`.

## 1. Create and activate a virtual environment

From the project root:

```bash
cd /path/to/sport-equipment-phase2
python3 -m venv .venv
source .venv/bin/activate
```



## 2. Upgrade pip and install dependencies

Install the required Python libraries:

```bash
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt
python3 -m pip install -e .
```

This installs the Flask app, database client, testing tools, and other dependencies required for development and testing.

## 3. Configure environment settings

Create a `.env` file in the project root based on the example template:

```bash
cp config/example.env .env
```

The example file contains the required MySQL settings:

```env
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_USER=root
MYSQL_PASSWORD=
MYSQL_DATABASE=equipment
```

Update the values to match your local database setup. The app loads these values automatically via `python-dotenv`. Leave `DB_SECRET_ARN` unset. On EC2, user-data writes the host, port, database name, and secret ARN, and the app reads the username and password from Secrets Manager with boto3.

> The app will fail to start if any required setting is missing.



## 4. Setup the database

Install MySQL with Homebrew on macOS and start the service before the next
step:

```bash
brew install mysql
```

Check that mysql is running.

```bash
brew services list
```

Start mysql, if not running.

```bash
brew services start mysql
```



## 5. Start the database

Make sure your MySQL server is running before starting the app in a new terminal.

```bash
mysql -u root
```

If you are using a fresh local database, create the required tables in virtual environment:

```bash
python3 scripts/create_table.py
python3 scripts/seed.py

```

These commands create the `Equipment` and `Ticket` tables and load the sample rows.

If you need to reset the schema later, you can also delete the tables with:

```bash
python3 scripts/delete_table.py
```

To verify `Equipment` and `Ticket` tables are in database in MySQL terminal.

```bash
USE equipment;
SHOW TABLES;
```



## 6. Start the app

Once the database is available and the environment is configured, run in virtual environment:

```bash
python3 -m equipment.app
```

This starts the Flask app on port `5000` by default.
Flask returns JSON from `/equipment`, `/tickets`, and `/health`; it does not
serve the browser pages.

## 7. Start the static pages

In a second terminal, from the repository root:

```bash
python3 -m http.server 8000 --directory src/ui
```

Open `http://127.0.0.1:8000/equipment.html`. `src/ui/config.js` detects
localhost and uses `http://127.0.0.1:5000` for API calls.

## 8. Load or reset data

Load seed data after the tables exist:

```bash
python3 scripts/initialize_database.py
# or, to explicitly seed:
python3 scripts/seed.py
```

To reset all application data:

```bash
python3 scripts/delete_table.py
python3 scripts/create_table.py
python3 scripts/seed.py
```

`initialize_database.py` creates the schema and seed data when the tables are
missing. `seed.py` asks before replacing existing equipment and ticket rows.

## 9. Run tests

The repository uses `pytest` for automated tests. From the project root after installing dependencies:

```bash
python3 -m pytest
```

This is the standard verification command for the project. Unit tests use an in-memory SQLite database, so they do not require a running MySQL server. The application itself, however, still expects the configured MySQL connection when running the full app.

## Useful notes

- The repo expects the project root to be the working directory when you run commands.
- If you see a database connection error, check that:
  - the database is running,
  - the `.env` file is populated correctly,
  - the tables were created with `python3 scripts/create_table.py`.
- If you are working in a fresh environment, reinstall dependencies after activating the venv:

```bash
python3 -m pip install -r requirements.txt
python3 -m pip install -e .
```



## Typical quick-start sequence

```bash
cd /path/to/sport-equipment-phase2
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt
python3 -m pip install -e .
cp config/example.env .env
python3 scripts/create_table.py
python3 scripts/seed.py
python3 -m equipment.app
```

This is the normal local startup flow for the project.
In another terminal, run
`python3 -m http.server 8000 --directory src/ui`.