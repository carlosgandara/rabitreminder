# Scheduling

Use the browser time zone at creation. Preserve the local clock time across daylight changes. Short months use the last valid day, returning to the original day when possible. Custom intervals are whole days. Done and Skip advance the original schedule. Snooze delays a due occurrence by ten minutes. Pause suppresses mail. Deleting a reminder deletes its history.

An unanswered occurrence becomes missed after 24 hours or at the next recurrence, whichever comes first. After extended downtime the worker records the outstanding missed occurrence and advances to the next future time. Each due reminder sends one email under normal conditions. The worker retries failures after five minutes. A crash after provider acceptance and before saving the result could cause a duplicate. Delivery is best effort.
