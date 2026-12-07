# RoomBook: Classroom Booking

RoomBook helps student groups find a free classroom. Choose a date, room and time, then enter an activity name. The app checks for conflicts before saving the booking. The daily schedule lists each activity, and a chart shows the total minutes booked per room.

[Open the booking app](https://roombook-course-zhx.streamlit.app) · [Browse the API](https://roombook-course-api.onrender.com/docs) · [View the repository](https://github.com/zhouxuanhong123-lab/roombook)

## Run locally

On Windows, install Python 3.12 with the Python Launcher, extract the project and double-click `Launch.cmd`. The first run installs the pinned dependencies. On the delivery computer, `Start RoomBook.cmd` next to the project folder uses the prepared environment. Keep the terminal open and press Ctrl+C to stop the frontend, backend and maintenance monitor together.

For manual setup, run the following in Windows Command Prompt from the project root:

```bat
py -3.12 -m venv venv
venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python start.py --open
```

The frontend uses port 8501 and the API uses port 8000 by default. To run them independently, activate the environment in separate terminals and run `python -m streamlit run frontend/app.py`, `python -m uvicorn backend.main:app --reload` and `python -m maintenance.controller monitor`. Copy `.env.example` to `.env` for local settings. If you change the API port, update `API_BASE_URL` as well. [Local frontend](http://127.0.0.1:8501) · [Local API documentation](http://127.0.0.1:8000/docs)

SQLite comes with Python. RoomBook creates the local database and tables on first startup. The dependency list includes the psycopg driver for hosted PostgreSQL. Backup and restore use Python and require no separate database utilities. For a local demonstration, run `python demo.py` against the running backend to add three fictional bookings for today. The public demo also contains bookings for December 7, 2026.

## Try the booking rule

1. On a day when A101 is free, book **Python Study Group** from 09:00 to 10:00.
2. Try booking A101 from 09:30 to 10:30 that day. The form reports a conflict.
3. Book A101 from 10:00 to 11:00. Both bookings appear in the schedule, and the chart shows 120 minutes for A101.

Each booking stores a UUID, classroom, date, activity title and two integer minute values. For example, 09:00 is minute 540. The API accepts three rooms: A101, A102 and B201. Within the same room and day, two intervals overlap when `start < other_end and other_start < end`. The end is exclusive, so adjacent classes can use the same room. The rule covers single-day bookings in campus local time. The API accepts 1440 as the end of the day. Recurring bookings, overnight bookings and individual user accounts are outside the project scope.

## Components and API

A form submission calls `POST /bookings`. FastAPI validates the body, then `BookingService.reserve` locks writes, checks intervals and saves the booking through SQLAlchemy. The API returns JSON. Streamlit queries the API again to refresh the schedule and chart. Application data comes from form submissions or the synthetic demo script. Tests use fictional activities and fixed dates.

| Endpoint | Operation | Responses |
| --- | --- | --- |
| GET /bookings | List bookings, optionally filtering by day and room | 200 with a list, including an empty list |
| POST /bookings | Create a booking | 201 on success, 409 for a conflict, 422 for invalid input, 503 during maintenance |
| GET /bookings/{id} | Retrieve a booking by UUID | 200 if found, 404 if missing |

## Programming paradigms and design decisions

- **Procedural.** The maintenance controller's `replace` function coordinates preflight checks, backup, provisioning, restoration, switching and verification. It saves the last confirmed step to disk so a run can resume.
- **Functional.** The pure function `overlaps` in `backend/domain.py` compares four minute values. It produces the same result for the same inputs and performs no I/O.
- **Object-oriented.** A `BookingService` instance owns the session for one request. It checks the maintenance gate and existing bookings within a transaction. The API converts domain exceptions into HTTP responses.

**Time representation.** Fixed hourly slots would exclude bookings that start at 09:15. Integer minutes support whole-minute input and make boundary cases easy to test. The timetable uses local wall-clock time, with no special handling for repeated hours at daylight-saving transitions.

**Concurrent writes.** Two simultaneous submissions could both see a room as free. A shared database row serializes the availability check and insert. Maintenance uses the same lock to wait for active writes. This is simple enough for three rooms, although a single lock limits write throughput.

**Instance replacement.** The controller retains the original instance while it restores and verifies the target. This requires an available second project slot in the free Neon organization. The old instance stays write-locked after the switch.

## Tests and CI

Run `python -m pytest -q`. Tests create isolated SQLite databases in temporary directories. The API integration test checks the HTTP response and the persisted row through the real ORM. The suite also covers boundary values, simultaneous submissions, the web form, damaged backups, provider rate limits, interrupted creation, repeated pagination cursors and explicit selection of a direct database endpoint. Cloud requests are simulated in the test suite. A separate live trial exercised the real services.

GitHub Actions runs the same suite on pushes and pull requests. In the debugging exercise, changing the first strict comparison to `<=` caused adjacent bookings to conflict. The unit test and the API integration test failed: the API returned 409 where the test expected 201. Restoring `<` made all 23 cases in that version pass. The final suite includes two additional provider regression cases, for 25 cases in total. The failing revision was tested on the separate `ci-demo` branch. Only `main` is deployed. [Failed CI run](https://github.com/zhouxuanhong123-lab/roombook/actions/runs/47828734759) · [Fixed CI run](https://github.com/zhouxuanhong123-lab/roombook/actions/runs/47828952332) · [Latest CI runs](https://github.com/zhouxuanhong123-lab/roombook/actions/workflows/tests.yml)

## Cloud deployment

1. Push the repository to GitHub with its directory structure and hidden configuration files. Create a PostgreSQL 17 project in a dedicated free Neon organization. Keep the default database `neondb` and role `neondb_owner`. Obtain the direct read-write URI with its TLS options.
2. Import `main` into Render using the supplied `render.yaml` Blueprint. Set `DATABASE_URL` in the service environment. Once deployed, check that `/bookings` returns JSON. Records are stored in Neon across backend restarts and deployments.
3. On Streamlit Community Cloud select the same repository, branch `main`, Python 3.12 and entry point `frontend/app.py`. Set the top-level app secret `API_BASE_URL = "https://your-service.onrender.com"`. Open the form, submit a fictional booking and verify it through the API. A sleeping free service may take time to start.

## Maintenance and recovery

Run the controller on a trusted computer with a durable `STATE_DIR` independent of the database and backend. Keep the state directory private. Store credentials in local environment variables or the provider's secret settings. The controller exposes no public maintenance endpoint. The backend has no background writers. Scheduled checks only inspect status.

Configure `NEON_API_KEY`, `NEON_ORG_ID`, `NEON_PROJECT_ID`, `NEON_REGION`, `PG_VERSION`, `RENDER_API_KEY`, `RENDER_OWNER_ID` and `RENDER_SERVICE_ID`. Verify the free organization's project quota and set `NEON_PROJECT_LIMIT`. The Neon credential needs permission to create a project. The Render credential needs permission to inspect the service, update its database connection and trigger a deployment.

1. Run `python -m maintenance.controller monitor` for asynchronous provider checks every `CHECK_SECONDS`, or use `python -m maintenance.controller check` once. The monitor records status and expiry when supplied.
2. At the authorized maintenance time, generate a unique run ID with `python -c "import uuid; print(uuid.uuid4())"`. Run `python -m maintenance.controller replace --source SOURCE_ID --service SERVICE_ID --run RUN_UUID`. The named resources identify the scope of authorization. The controller checks identities, plan, capacity, region and database version. It locks writes, takes a final backup, then creates the target.
3. The JSON backup includes a UTC timestamp, source and run IDs, format version, complete bookings, conflict-check results and a SHA-256 digest. The controller recreates the schema, restores typed data, compares the full records and verifies the rule. Application-generated UUIDs allow further inserts. The business data occupies one table.
4. The controller changes only Render's `DATABASE_URL` and waits for deployment. It compares all bookings returned by the API, writes a uniquely identified probe to the target, reads it back through Render and removes it. It records the active instance and successful verification before reopening normal writes. The monitor then checks the target.
5. The local evidence comprises `maintenance.log`, `RUN_UUID.json`, `RUN_UUID.backup.json` and `active.json` under `STATE_DIR`. The published trial includes a log extract, final state and a link to the original backup. [Cloud replacement trial](evidence/cloud-trial.md)

**Interrupted runs.** Preserve the entire state directory and retry with the same arguments and run ID. Reads use bounded retries. If a create response was lost, the controller searches the provider inventory by run name and stops when the result is ambiguous. If the deployment response was lost, verify the deployment in Render and supply `--deploy-id DEPLOY_ID`. If no deployment started, trigger one for that service first. After a restore or verification failure, correct the cause before resuming. Repeating a completed run exits safely. Cleanup requires separate authorization. If the source is inaccessible, document the time of a verified backup and any potentially missing later changes before authorizing recovery.

## Presentation outline (15 minutes)

| Minutes | Demonstration |
| --- | --- |
| 0–4 | Create a booking, try an overlapping time, then try an adjacent slot. Explain the chart totals. |
| 4–7 | Trace the form submission through `main.py`, `service.py` and `domain.py`. Explain the pure function, service object, transaction and HTTP 409. |
| 7–11 | Show the integration test, the failed and fixed CI runs, the two real cloud instances, restored records and controlled write. |
| 11–15 | Predict what happens if a booking following a 09:00–10:00 class starts at 09:59. Submit the change and explain the result and the locking trade-off. |

## Sources and AI use

The project code and synthetic data were created for this assignment. OpenAI Codex assisted with design, implementation, testing, debugging and English translation. Automated tests, browser submissions, process restarts and a live database replacement were used to check the results. No optional extensions are claimed. [Neon project API](https://neon.com/docs/reference/api/projects/create-project) · [Neon connection URI](https://neon.com/docs/reference/api/projects/get-connection-uri) · [Render environment variable API](https://api-docs.render.com/reference/update-env-var)
