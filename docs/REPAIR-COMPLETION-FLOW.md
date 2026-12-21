# Repair completion workflow – fix and verification

## Root cause

The technician `mission-detail.html` and `progress.html` pages were static mockups. The progress form used a presentation-only `data-go` attribute and did not call the repair-action or submit-for-confirmation APIs. As a result, the user could see a button/page transition without persisting a repair report or moving the workflow to station-manager confirmation.

The API already required at least one repair action before `POST /faults/{id}/submit-for-confirmation`; the old UI did not create that action. The submit endpoint also updated `workflow_status` only, leaving the public `status` field as `IN_PROGRESS`, which made some status displays and reports appear stale.

## Changes

- Technician mission details and repair progress pages are now API-driven and use the authenticated technician session.
- The technician enters an action description and optional result/parts notes. The UI first calls `POST /faults/{id}/actions`, then calls `POST /faults/{id}/submit-for-confirmation`.
- Submission validates that the technician has the active assignment and at least one repair action.
- Submission changes both `workflow_status` and `status` to `WAITING_CONFIRMATION`, writes status/workflow history, and creates the station-manager notification.
- The station-manager fault list now has a **جزئیات و گزارش** action. It loads fault details, repair actions, and the complete timeline from the existing APIs.
- Station-manager final approval records the actual previous status in status history and closes the active assignment.
- A technician can still see their own completed jobs in their history after the manager closes the assignment.

## APIs used

- `GET /faults`
- `GET /faults/{fault_id}/history`
- `GET /faults/{fault_id}/actions`
- `POST /faults/{fault_id}/actions`
- `POST /faults/{fault_id}/submit-for-confirmation`
- `POST /faults/{fault_id}/confirm-completion`
- `POST /faults/{fault_id}/reject-completion`
- `GET /reports/me`
- `GET /notifications`

## Verified end-to-end scenario

On a disposable copy of the supplied SQLite database, an isolated fault was created and assigned to a CNG technician at station `SEM-001`. The test then:

1. Authenticated as the assigned technician and confirmed the mission appeared in `GET /faults`.
2. Added a repair action with description and parts/result notes.
3. Submitted the report for station confirmation.
4. Authenticated as the station manager and confirmed `status` and `workflow_status` both became `WAITING_CONFIRMATION`.
5. Confirmed the manager could retrieve the repair report, workflow timeline, and notification.
6. Confirmed final completion as station manager.
7. Confirmed both statuses became `COMPLETED`, the manager report endpoint counted the completed job, and the technician could still see the completed mission in personal history.

Result: PASS. The scenario ran against a temporary database copy; the supplied project database was restored byte-for-byte afterward and is not included in the delivery ZIP.

## Manual browser check

1. Sign in as a technician with an active assignment.
2. Open **ماموریت‌های من** → **مشاهده جزئیات**.
3. Choose **ثبت گزارش تعمیر / اعلام اتمام**.
4. Enter a repair description (at least five characters) and optional result/parts notes; submit.
5. Sign in as the station manager and open **مدیریت و تأیید خرابی‌ها**.
6. The job should show **در انتظار تأیید اتمام**. Open **جزئیات و گزارش** to see the technician's report and timeline.
7. Approve completion or reject it with a reason. Approval changes the status to **تکمیل‌شده**; rejection sends it back for reassignment.

A real Windows browser session was not available in this environment, so browser rendering and clicking remain to be verified on the user's computer.
