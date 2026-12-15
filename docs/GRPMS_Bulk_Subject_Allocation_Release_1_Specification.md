# GRPMS Feature Specification
## Bulk Subject Allocation to One Teacher — Release 1

**Document type:** Developer / DevOps implementation handoff  
**Product:** GRPMS (`grpms.live`)  
**Feature area:** Subject Allocation  
**Release:** 1 — One shared class group  
**Implementation target:** Development first; production only after acceptance testing

---

## 1. Purpose

Add a bulk operation to the existing Subject Allocation area. An authorized school administrator should be able to select **one teacher**, **multiple subjects**, and **one shared group of classes**, then submit once to create the required individual teacher–subject–class allocation records.

Example:
- Teacher: Mr. Musa
- Subjects: Mathematics, Further Mathematics, Basic Science
- Classes: JSS 1A, JSS 1B, JSS 2A

The system creates the individual records for every selected subject/class combination, subject to validation and the existing allocation rules. This is a convenience feature over the current allocation model, not a new allocation data structure.

## 2. Release 1 scope

### Included
- Add a clearly labelled **Bulk Subject Allocation** workflow within the existing Subject Allocation area.
- Select exactly one teacher per submission.
- Select one or more subjects.
- Select one or more classes as a shared class group.
- Show a review summary before submission, consistent with the existing interface.
- Validate all submitted IDs on the server.
- Create ordinary allocation records using the existing model and application conventions.
- Detect existing subject/class allocations and skip them without creating duplicates.
- Show a result summary distinguishing created and already-existing allocations.
- Preserve the existing single-subject and batch-class allocation workflows.
- Add automated tests for the new workflow and regression tests for existing workflows.

### Explicitly out of scope
Do not implement in this release:
- Different class selections for different subjects.
- Multiple teachers in one submission.
- Bulk deletion, reassignment, or editing of existing allocations.
- A new allocation table or redesign of the current schema.
- Changes to scores, report cards, teacher dashboards, class lists, or subject-list behavior.
- Unrelated allocation business-rule changes.
- A general redesign of the Subject Allocation page.
- New roles or permissions unless inspection proves the current authorization system cannot safely support the feature.

Subject-by-subject class selection is deliberately deferred to a later release.

## 3. Existing rules to preserve

The current allocation model represents an individual allocation involving a teacher, a subject, and a class. The bulk operation must create multiple ordinary records in that existing structure. It must not store multiple subjects or classes in a combined record.

The project has an existing uniqueness rule:

`uq_subject_class` — `subject_id` + `class_id`

Preserve this constraint exactly. A subject already allocated to a class must not be allocated to that same class again, regardless of the selected teacher. Do not weaken, remove, or bypass the constraint.

Before coding, inspect the actual Subject Allocation route, template, model, form handling, authorization checks, and current single-subject/batch-class implementation. Reuse actual project names and conventions. Do not guess route names, template names, or service functions.

## 4. Expected user experience

Add a separate bulk-allocation section, tab, or clearly distinguishable mode within the existing Subject Allocation interface. Choose the least disruptive option consistent with the current page. Do not replace the existing interface.

### Step 1 — Teacher
- Display teachers the logged-in user is authorized to allocate for the current school.
- Require exactly one teacher.
- Verify the teacher on the server; do not trust a browser-submitted ID.

### Step 2 — Subjects
- Display subjects belonging to the current school and eligible under existing rules.
- Allow multiple selections using checkboxes or an equivalent multi-select control.
- Require at least one subject.
- Select All / Clear All may be added if they fit the existing UI.

### Step 3 — Shared class group
- Display classes belonging to the current school and eligible under existing rules.
- Allow multiple selections.
- Require at least one class.
- Make it explicit in the interface that **every selected subject will be allocated to every selected class**.

### Step 4 — Review
Summarize the selected teacher, subjects, classes, and number of requested subject/class combinations. Calculate the count as:

`number of selected subjects × number of selected classes`

This is a user-facing preview only. The server must independently validate and calculate all values.

### Step 5 — Results
After processing, clearly report:
- **Created:** new allocations successfully committed.
- **Already allocated:** existing subject/class combinations skipped.
- **Rejected:** invalid selections/combinations, if applicable.

Identify affected subjects and classes by name where practical. Never report a record as created unless it was committed.

## 5. Validation, authorization, and school isolation

All validation must happen on the server. Browser validation is only a usability aid.

Reject missing teacher, empty subject selection, empty class selection, malformed/nonexistent IDs, and invalid duplicate submitted IDs (unless the existing form framework safely normalizes them).

Derive the school context from the authenticated user and existing authorization logic. Do not trust a submitted `school_id`.

Verify that:
- the selected teacher belongs to the authorized current school;
- every selected subject belongs to that same school;
- every selected class belongs to that same school.

Use the existing role and permission checks. Do not broaden access. Unauthorized users must be blocked from both viewing and directly submitting the operation, including by manually posting to its endpoint.

## 6. Existing allocations and duplicate handling

For each selected subject/class combination:
- If it does not exist, it is eligible for creation for the selected teacher.
- If it already exists, skip it and include it in the “Already allocated” result.
- Never create a duplicate.
- Never silently overwrite or transfer an existing allocation to the selected teacher.
- Do not automatically delete or modify existing allocations.

The database uniqueness constraint remains the final safeguard, including during simultaneous submissions.

## 7. Transaction safety

Follow the project's existing SQLAlchemy session and transaction conventions.

Recommended processing:
1. Validate all selections and school ownership before writing.
2. Identify subject/class combinations that already exist.
3. Add only eligible new allocation records.
4. Commit the new records as one batch.
5. If an unexpected database error occurs during writing or commit, roll back the uncommitted batch and show an appropriate error.

Do not leave the session in a failed transaction state. Handle a uniqueness race safely: if another request creates a conflicting allocation between the pre-check and commit, roll back, re-read the relevant combinations, and report them as already allocated where appropriate. Do not suppress unrelated database exceptions.

If the project already has a well-established partial-success pattern, it may be used only if it preserves data integrity and reports outcomes accurately. Document any deviation from the recommended transaction behavior.

## 8. UI expectations

- Match the existing GRPMS interface.
- Clearly label Teacher, Subjects, and Classes.
- Make the shared-class-group behavior unmistakable.
- Allow the administrator to review selections before submission.
- Prevent submission when required selections are missing, while retaining server-side validation.
- Prevent accidental repeated submissions where practical.
- Distinguish successful, skipped-existing, and error outcomes.
- Preserve the current single-allocation and batch-class interfaces and behavior.
- Ensure the workflow is usable on mobile screens.

## 9. Data model and migration boundary

**Expected: no database schema change and no Alembic migration.**

The existing allocation records already represent the required teacher/subject/class combinations. The bulk workflow should create multiple records using that structure.

Do not add a bulk-allocation table, JSON/comma-separated fields, or alter/remove the uniqueness constraint. Do not change primary keys, foreign keys, unrelated columns, or production data as part of this feature.

If repository inspection reveals that the actual schema/model differs from these assumptions, stop and document the discrepancy before proposing a migration. Do not silently introduce a schema change.

## 10. Suggested implementation sequence

1. Inspect the actual Subject Allocation page, route, model, validation, authorization, and batch-class logic.
2. Identify existing behavior and the project's test commands.
3. Design the additive UI workflow using existing conventions.
4. Implement server-side validation and school/role checks.
5. Implement bulk creation with duplicate protection and transaction safety.
6. Implement accurate result reporting.
7. Add automated tests for the new feature and security boundaries.
8. Run regression tests and inspect the final code diff.
9. Test manually on the development server using development/test data.
10. Commit and push through the project's normal Git workflow. Deploy to production only after Section 12 passes.

Do not combine this feature with unrelated refactoring or database repairs.

## 11. Required automated tests

Use the existing test framework, fixtures, and conventions.

### New workflow
1. An authorized administrator can allocate multiple subjects to one teacher across multiple selected classes.
2. The expected individual allocation records are created.
3. A one-subject/one-class selection works.
4. Missing teacher is rejected.
5. Empty subject selection is rejected.
6. Empty class selection is rejected.
7. Invalid/nonexistent IDs are rejected safely.
8. A teacher from another school is rejected.
9. A subject from another school is rejected.
10. A class from another school is rejected.
11. Unauthorized users cannot view or submit the operation.
12. Existing subject/class combinations are skipped and reported.
13. Repeated submissions create no duplicates.
14. A database write/commit failure is rolled back safely.
15. A conflicting concurrent allocation does not create a duplicate or leave the session unusable.

### Regression coverage
16. Existing single-subject allocation still works.
17. Existing batch-class allocation still works.
18. Existing uniqueness behavior remains enforced.
19. Existing allocation listing/display behavior remains unchanged.
20. Existing school and role isolation behavior remains unchanged.

Tests must assert database state as well as response status/messages. A successful page render alone is not proof that allocations were saved correctly.

## 12. Development acceptance checklist — mandatory before production

Test on the development server first.

- [ ] Existing Subject Allocation page loads normally.
- [ ] Existing single-subject allocation works.
- [ ] Existing batch-class allocation works.
- [ ] One teacher can be selected.
- [ ] Multiple subjects can be selected.
- [ ] Multiple classes can be selected as one shared group.
- [ ] The review summary shows the correct teacher, subjects, classes, and combination count.
- [ ] Submission creates the correct individual allocation records.
- [ ] Existing subject/class combinations are skipped and reported.
- [ ] Re-submission creates no duplicates.
- [ ] Empty selections and invalid IDs are rejected safely.
- [ ] Cross-school teacher, subject, and class IDs are rejected.
- [ ] Unauthorized access is blocked.
- [ ] A failed database operation does not leave partial uncommitted records or a broken session.
- [ ] The interface is usable on a mobile screen.
- [ ] Relevant automated tests pass.
- [ ] Existing regression tests pass.
- [ ] The final diff contains no unrelated changes.
- [ ] No migration is included unless a separately documented schema discrepancy was found and approved.

Record the development test results and tested commit hash before production deployment.

## 13. Production deployment boundary

Production deployment is a separate step. It must not happen automatically as part of development testing.

Before deployment:
1. Confirm the feature is committed and pushed to the intended branch.
2. Confirm the tested commit hash is the one being deployed.
3. Confirm automated tests and the development checklist passed.
4. Review the diff for unrelated changes.
5. Confirm whether a migration is required. This specification expects none.
6. Follow the project's established backup and deployment procedure.

After deployment:
- Verify the Subject Allocation page loads.
- Verify the existing single-subject workflow.
- Verify the existing batch-class workflow.
- Perform a controlled bulk-allocation smoke test using an appropriate test record or approved school data.
- Confirm the resulting records and duplicate protection.
- Check application logs for errors.

If an existing workflow regresses, stop and use the project's established application-code rollback procedure. Do not improvise a production database change to compensate for an application bug.

## 14. Definition of done

Release 1 is complete only when:
- one teacher can receive multiple selected subjects across one shared selected class group;
- each allocation is stored as an ordinary existing allocation record;
- existing combinations are skipped and clearly reported;
- authorization, school isolation, and uniqueness are enforced server-side;
- existing allocation workflows remain unchanged;
- automated tests and development acceptance checks pass;
- the tested commit is identified and documented;
- production deployment is performed separately and verified.

## 15. Future enhancement — deferred

A later release may allow different class groups per subject, for example:
- Mathematics → JSS 1A, JSS 1B
- Further Mathematics → JSS 2A
- Basic Science → JSS 1A, JSS 2A

That requires a more flexible subject-by-subject selection interface and is not part of Release 1. Do not implement it pre-emptively.

---

## Final instruction to the implementation team

Treat this as a narrowly scoped, additive feature. Inspect the actual GRPMS code before editing. Reuse the current allocation model, authorization, school-scoping, and transaction conventions. Preserve the existing uniqueness constraint and existing workflows. Implement and verify in development first. Do not deploy to production until the acceptance checklist is complete and the owner has approved deployment.
