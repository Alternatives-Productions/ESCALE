# Task statuses

One vocabulary for the state of a task — a department of an asset or shot —
everywhere in THE PROTOCOL: in Kitsu, in ESCALE, in reviews and dailies.
Eight words, in workflow order.

| Status | Meaning |
| --- | --- |
| **Todo** | Not started |
| **Ready** | Ready to be picked up by someone |
| **WIP** | Actively working on it |
| **Waiting For Approval** | Uploaded and ready for supervisor review |
| **Retake** | Changes requested — check the comment thread |
| **Could Be Better** | Approved, but can have a retake if we have budget and time |
| **Done** | Approved and complete |
| **OMIT** | We don't need this task anymore |

## How they flow

```
Todo -> Ready -> WIP -> Waiting For Approval -> Done
                 ^             |
                 +-- Retake <--+   (or Could Be Better = approved, retake if time)
OMIT can be set from anywhere: the task is no longer needed.
```

- **Todo → Ready** is the coordinator's call: the inputs exist, someone can
  take it.
- **WIP → Waiting For Approval** is the artist's call: the work is uploaded
  or published and can be reviewed.
- **Waiting For Approval → Done / Retake / Could Be Better** is the
  supervisor's call. *Could Be Better* is an approval: the shot moves on, and
  the note stays as a candidate retake if budget and time allow.
- **OMIT** removes the task from every count — not a failure, the plan changed.

## Rules

1. One status per task, never two. If two things are true, the later step in
   the flow wins.
2. **A status change is a message.** Retake without a comment is not a
   retake; write what to change where the team reads it.
3. Only supervisors set *Done*, *Could Be Better* and *Retake*; only
   coordinators set *Ready* and *OMIT*; artists move
   *Ready → WIP → Waiting For Approval*.
4. Tools may **derive** a status automatically. In ESCALE: no versions =
   Todo, versions = WIP, a publish = Done. A status set by hand always beats
   the derived one; a task inherits its department's status unless given its
   own.

## In ESCALE

Click any status pill (department or task row, or in the inspector) to pick
one. *Automatic* returns a department to the derived value; *Same as the
department* removes a task's own status. Completion counts Done and Could Be
Better as 1, Waiting For Approval as ¾, WIP and Retake as ½, Todo and Ready
as 0; OMIT departments are left out of the count.
