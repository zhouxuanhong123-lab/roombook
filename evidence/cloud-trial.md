# Cloud database replacement trial

On December 7, 2026, RoomBook moved from Neon project `misty-hall-55331554` to the independently provisioned project `twilight-credit-88046805`. Both ran PostgreSQL 17 in Frankfurt on a free plan. Render deployment `dep-dcbbdtm7bikc73d4v3kg` switched the backend to the new database.

| Budapest time | Observed event |
| --- | --- |
| 14:38:37 | The scheduled asynchronous provider check reported the source endpoint as active. The trial used a planned maintenance window. |
| 14:38:49 | The controller blocked application writes and saved the final backup on its own computer. It contained three fictional bookings entered through the deployed API. |
| 14:38:51 | Neon returned a new project ID. The original instance remained available with writes locked. |
| 14:39:02 | All three bookings were restored. IDs, dates, rooms, times and titles matched. The reference enquiry for 09:00–10:00 reported a conflict in A101 and availability in B201. |
| 14:39:03 | The controller updated the service's database connection through the Render API and started a deployment. |
| 14:40:24 | The deployed API returned all restored records. With normal writes still locked, the controller inserted a unique probe, read it back through the API and removed it. It saved the active instance ID and reopened normal writes. |
| 14:40:34 | The next scheduled check targeted the new instance and reported it as active. |

**Post-switch browser check.** Two submissions used the same date and time. The attempt in A101 produced a conflict. The attempt in A102 succeeded and brought the schedule to four bookings. The four demo activity titles were subsequently translated into English while preserving their IDs. [Public schedule data](https://roombook-course-api.onrender.com/bookings?day=2026-12-07)

**Trial environment.** Direct PostgreSQL connections from the controller computer timed out. The controller used an authenticated Neon CLI session to call the provider API asynchronously and carried PostgreSQL traffic over Neon's TLS WebSocket endpoint. SQLAlchemy performed real lock, backup, restore and probe operations. Render used the direct PostgreSQL connection. Initial checks exposed two provider details: the final empty page could repeat its cursor, and the default URI could point to a connection pool. Both cases were corrected and covered by regression tests before the same run resumed.

**Evidence.** The historical backup contains the activity titles as they existed at the time of the trial. Its original checksum is recorded in the result file. The English example is a translated copy with its own checksum.

- [Timestamped run log](cloud-trial.log)
- [Final state and original SHA-256 digest](result.json)
- [Original backup at the trial revision](https://github.com/zhouxuanhong123-lab/roombook/blob/1abee021b982908a2fdcb55aa7c0d6058254064f/evidence/synthetic-backup.json)
- [English example backup](example-backup.en.json)
