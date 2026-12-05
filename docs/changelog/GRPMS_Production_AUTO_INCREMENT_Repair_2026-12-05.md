# Production Database AUTO_INCREMENT Repair and Schema Integrity Recovery

**Project:** GRPMS (`grpms.live`)\
**Environment repaired:** PythonAnywhere production\
**Database:** `CyberDodoo$grpms`\
**Database server:** MySQL 8.0.42\
**Repair window:** 4--5 December 2026\
**Documentation prepared:** 5 December 2026\
**Status:** Repair completed; database checks and application smoke
tests passed

------------------------------------------------------------------------

## 1. Executive summary

Between 4 and 5 December 2026, the GRPMS production database experienced
repeated insert failures across several parts of the application. The
common error was a duplicate primary-key value of `0`, for example:

``` text
Duplicate entry '0' for key 'users.PRIMARY'
Duplicate entry '0' for key 'academic_sessions.PRIMARY'
Duplicate entry '0' for key 'teachers.PRIMARY'
Duplicate entry '0' for key 'classes.PRIMARY'
Duplicate entry '0' for key 'subject_allocations.PRIMARY'
Duplicate entry '0' for key 'subjects.PRIMARY'
```

The investigation found that a number of integer primary-key columns in
production did not have the MySQL `AUTO_INCREMENT` attribute.
Consequently, inserts that relied on MySQL to generate a new primary-key
value could attempt to use `0` or otherwise fail to obtain the next
generated identifier correctly.

The production database had seven additional integer primary-key columns
without `AUTO_INCREMENT`:

1.  `coupon_activations.id`
2.  `coupons.id`
3.  `schools.id`
4.  `scores.id`
5.  `section_mark_schemes.id`
6.  `subject_allocations.id`
7.  `subjects.id`

The repair was carried out directly against the production schema. It
preserved existing records and the three existing records whose primary
key was `0`:

-   `schools.id = 0`
-   `subjects.id = 0`
-   `subject_allocations.id = 0`

To avoid breaking referential integrity while changing parent primary
keys, the relevant foreign-key constraints were temporarily dropped, the
affected zero-ID records and their dependent references were moved to
temporary unused IDs, the columns were altered, and the original zero
IDs and references were restored. The foreign-key constraints were then
recreated.

The final database audit returned no integer primary-key columns missing
`AUTO_INCREMENT`. The final foreign-key listing contained all 12
constraints temporarily removed for the repair, as well as the other
existing relationships. The user subsequently confirmed that the
previously affected GRPMS operations were working normally.

**Important:** This document records a direct production schema repair.
No new Alembic migration was created as part of this operation. The
application code was not changed to perform this database repair.

------------------------------------------------------------------------

## 2. Environment and scope

### 2.1 Environments

  Item                         Value
  ---------------------------- ---------------------------------------
  Application                  GRPMS
  Production checkout          `/home/CyberDodoo/grpms_v2`
  Local development checkout   `~/grpms.live`
  Production database          `CyberDodoo$grpms`
  Production database engine   MySQL 8.0.42
  Local development database   `grpms_dev`
  Local database engine        MariaDB 12.3.2
  Migration revision checked   `0004_enforce_school_code_uniqueness`

The production database connection was made from the PythonAnywhere
console using:

``` bash
mysql -h CyberDodoo.mysql.pythonanywhere-services.com \
  -u CyberDodoo -p 'CyberDodoo$grpms'
```

The local development database was accessed from Termux using:

``` bash
mariadb -u root grpms_dev
```

The production database and local development database both reported
Alembic revision:

``` text
0004_enforce_school_code_uniqueness
```

### 2.2 Scope of this repair

The scope was limited to restoring automatic ID generation on the
affected integer primary-key columns and preserving their relationships.

The work did **not** include:

-   changing the GRPMS business rules;
-   changing the subject/class/teacher allocation uniqueness rule;
-   deleting the existing school, subject, allocation, student, score,
    or user records;
-   changing the application models as part of this repair;
-   creating or applying a new Alembic migration;
-   resetting or rebuilding the production database.

The repair was performed on the existing production database.

------------------------------------------------------------------------

## 3. Symptoms and affected operations

The first visible symptom was that operations which should create new
records failed with a duplicate primary-key value of `0`.

The following routes and tables were involved in the reported errors:

  -------------------------------------------------------------------------------------
  Application area / route              Table                   Reported issue
  ------------------------------------- ----------------------- -----------------------
  `/superadmin/staff`                   `users`                 Duplicate primary key
                                                                `0`

  `/superadmin/staff`                   `teachers`              Duplicate primary key
                                                                `0`

  `/superadmin/academic-setup`          `academic_sessions`     Duplicate primary key
                                                                `0`

  `/admin/classes`                      `classes`               Duplicate primary key
                                                                `0`

  `/admin/manage_allocations`           `subject_allocations`   Duplicate primary key
                                                                `0`

  `/admin/manage_subjects`              `subjects`              Duplicate primary key
                                                                `0`

  `/superadmin/notifications/compose`   `notifications`         Duplicate primary key
                                                                `0`
  -------------------------------------------------------------------------------------

The error messages were evidence of an ID-generation problem, but they
did not by themselves prove which schema property was wrong. The
investigation therefore examined the actual production table definitions
and metadata.

### 3.1 Why `AUTO_INCREMENT` matters

For a typical MySQL table with an integer primary key:

``` sql
CREATE TABLE example_records (
    id INT NOT NULL AUTO_INCREMENT,
    description VARCHAR(100) NOT NULL,
    PRIMARY KEY (id)
);
```

an insert can omit the `id` column:

``` sql
INSERT INTO example_records (description)
VALUES ('Example record');
```

MySQL generates the next ID automatically.

If the column is instead defined as:

``` sql
id INT NOT NULL
```

then the database is not configured to generate a new ID automatically.
An application insert that omits the ID may fail, or an insert path that
supplies a default/zero value may collide with an existing primary key.

A primary key guarantees uniqueness; it does not, by itself, guarantee
automatic ID generation. The `AUTO_INCREMENT` attribute is a separate
column property.

------------------------------------------------------------------------

## 4. Investigation and evidence

### 4.1 Check the migration revision

The Alembic version table was checked in both environments. Both
reported:

``` text
0004_enforce_school_code_uniqueness
```

This was useful evidence, but it did not prove that the physical schemas
were identical.

**Lesson:** an Alembic revision records which migrations the database
believes have been applied. It is not a complete live schema comparison.
A database can have the expected revision and still have schema drift
caused by manual DDL, incomplete restores, imports, or other changes.

### 4.2 Compare an affected table definition

The local development definition of `subjects` included:

``` sql
CREATE TABLE `subjects` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `school_id` int(11) NOT NULL,
  `subject_name` varchar(64) NOT NULL,
  `subject_code` varchar(10) NOT NULL,
  `section` varchar(30) NOT NULL DEFAULT 'All Sections',
  `arabic_name` varchar(100) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_subject_code_school` (`subject_code`,`school_id`),
  KEY `school_id` (`school_id`),
  CONSTRAINT `subjects_ibfk_1`
    FOREIGN KEY (`school_id`) REFERENCES `schools` (`id`)
);
```

The production definition showed:

``` sql
`id` int NOT NULL
```

rather than:

``` sql
`id` int NOT NULL AUTO_INCREMENT
```

The primary key existed, but automatic ID generation was missing.

Useful commands for inspecting a table definition:

``` sql
SHOW CREATE TABLE subjects\G
```

Run the same command against local and production databases when
comparing their physical definitions.

### 4.3 Find integer primary keys without `AUTO_INCREMENT`

The following metadata query was used to identify integer primary-key
columns that did not have the `AUTO_INCREMENT` attribute:

``` sql
SELECT
    TABLE_NAME,
    COLUMN_NAME,
    EXTRA
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND COLUMN_KEY = 'PRI'
  AND DATA_TYPE IN ('int', 'bigint', 'smallint', 'mediumint')
  AND EXTRA NOT LIKE '%auto_increment%'
ORDER BY TABLE_NAME;
```

Before the repair, this query identified seven tables:

  Table                    Column
  ------------------------ --------
  `coupon_activations`     `id`
  `coupons`                `id`
  `schools`                `id`
  `scores`                 `id`
  `section_mark_schemes`   `id`
  `subject_allocations`    `id`
  `subjects`               `id`

The query was intentionally based on `information_schema`, which reports
the actual live schema rather than relying only on model declarations or
migration files.

### 4.4 Record counts and ID ranges

The following table records the row counts and ID ranges captured during
the investigation. These figures describe the database at the time of
the audit; they are not permanent expected counts.

  Table                       Rows   Minimum ID   Maximum ID
  ------------------------ ------- ------------ ------------
  `coupon_activations`         125            1          125
  `coupons`                    139            1          139
  `schools`                      2            0            2
  `scores`                   2,802            1        2,802
  `section_mark_schemes`         4            1            4
  `subject_allocations`        102            0          101
  `subjects`                    34            0           33

These ranges helped determine temporary unused IDs for the records that
already had ID `0`.

### 4.5 Identify foreign-key dependencies

Before altering the parent primary-key columns, the foreign-key
relationships referencing the affected tables were inspected.

The dependency query was:

``` sql
SELECT
    TABLE_NAME,
    CONSTRAINT_NAME,
    REFERENCED_TABLE_NAME
FROM information_schema.KEY_COLUMN_USAGE
WHERE CONSTRAINT_SCHEMA = DATABASE()
  AND REFERENCED_TABLE_NAME IS NOT NULL
ORDER BY TABLE_NAME;
```

The relevant relationships included:

  Child table              Constraint                      Parent table
  ------------------------ ------------------------------- --------------
  `coupon_activations`     `coupon_activations_ibfk_3`     `coupons`
  `academic_sessions`      `academic_sessions_ibfk_1`      `schools`
  `classes`                `classes_ibfk_1`                `schools`
  `coupons`                `coupons_ibfk_1`                `schools`
  `notifications`          `notifications_ibfk_2`          `schools`
  `section_mark_schemes`   `section_mark_schemes_ibfk_1`   `schools`
  `students`               `students_ibfk_2`               `schools`
  `subjects`               `subjects_ibfk_1`               `schools`
  `teachers`               `teachers_ibfk_2`               `schools`
  `users`                  `users_ibfk_1`                  `schools`
  `scores`                 `scores_ibfk_2`                 `subjects`
  `subject_allocations`    `subject_allocations_ibfk_2`    `subjects`

There were 12 relevant foreign-key constraints to account for during the
repair.

**Why this mattered:** changing a referenced parent ID while child
tables still point to it can violate referential integrity. The
dependent constraints had to be handled deliberately, and the child
references had to be kept consistent with the temporary parent IDs.

------------------------------------------------------------------------

## 5. Special consideration: existing ID `0` records

The audit found three existing records with primary key `0` among the
seven tables:

  Table                     Existing ID Preservation requirement
  ----------------------- ------------- --------------------------
  `schools`                           0 Preserve
  `subjects`                          0 Preserve
  `subject_allocations`               0 Preserve

These were valid existing records in the database and were not to be
deleted or permanently renumbered.

The school record with `schools.id = 0` was referenced by several tables
through `school_id`, including:

-   `academic_sessions`
-   `classes`
-   `coupons`
-   `notifications`
-   `section_mark_schemes`
-   `students`
-   `subjects`
-   `teachers`
-   `users`

The subject record with `subjects.id = 0` was referenced by:

-   `scores.subject_id`
-   `subject_allocations.subject_id`

The allocation row with `subject_allocations.id = 0` was also preserved.
Its recorded relationship values included `teacher_id = 7`,
`subject_id = 0`, and `class_id = 18`.

### 5.1 Why a temporary ID was used

A temporary unused ID allowed the repair to move the existing zero-ID
record out of the way while the column was altered. Once
`AUTO_INCREMENT` had been added, the original ID `0` and the related
child references could be restored.

The temporary values were calculated from the live data:

``` sql
SELECT MAX(id) + 1 AS next_available_id FROM schools;
SELECT MAX(id) + 1 AS next_available_id FROM subjects;
SELECT MAX(id) + 1 AS next_available_id FROM subject_allocations;
```

The values obtained during this repair were:

``` text
@school_tmp     = 2
@subject_tmp    = 34
@allocation_tmp = 102
```

These values are historical records of this repair, not values to reuse
blindly in another database or future repair. Always calculate temporary
IDs from the current database.

------------------------------------------------------------------------

## 6. Backup and preparation

Before the production schema changes, a database backup was created from
the PythonAnywhere environment:

``` bash
mysqldump --single-transaction --no-tablespaces \
  -h CyberDodoo.mysql.pythonanywhere-services.com \
  -u CyberDodoo -p 'CyberDodoo$grpms' \
  > ~/grpms_before_auto_increment_repair.sql
```

The resulting file was checked with:

``` bash
ls -lh ~/grpms_before_auto_increment_repair.sql
```

The reported file size was approximately 245 KB.

An earlier backup from 4 December was also present:

``` text
~/grpms_production_backup_2026-12-04.sql
```

**Operational note:** a backup is not proven restorable merely because
the dump file exists. For future high-risk database work, periodically
test restoration into a separate test database or environment.

------------------------------------------------------------------------

## 7. Repair procedure performed

> The following section documents the sequence used. It is an audit
> trail, not a recommendation to rerun the commands. The repair has
> already been completed. Do not replay the DDL against production
> without first checking the current schema and data.

### 7.1 Preserve zero values during the controlled ID move

The MySQL session mode was changed to include `NO_AUTO_VALUE_ON_ZERO`:

``` sql
SET SESSION sql_mode =
    CONCAT(@@SESSION.sql_mode, ',NO_AUTO_VALUE_ON_ZERO');
```

This mode makes MySQL treat an explicitly supplied `0` as a literal zero
for an `AUTO_INCREMENT` column rather than automatically generating a
new value.

It was important for restoring the original ID `0` values after the
columns had been changed.

The session's original mode had been:

``` text
NO_ENGINE_SUBSTITUTION
```

After the repair, it was restored:

``` sql
SET SESSION sql_mode = 'NO_ENGINE_SUBSTITUTION';
```

This was a session-level change, not a permanent server-wide
configuration change.

### 7.2 Temporarily remove the relevant foreign keys

The 12 relevant constraints were temporarily dropped so the parent IDs
and matching child references could be moved in a controlled sequence.

The constraint names were:

``` text
coupon_activations_ibfk_3
academic_sessions_ibfk_1
classes_ibfk_1
coupons_ibfk_1
notifications_ibfk_2
section_mark_schemes_ibfk_1
students_ibfk_2
subjects_ibfk_1
teachers_ibfk_2
users_ibfk_1
scores_ibfk_2
subject_allocations_ibfk_2
```

The constraints were not intended to be permanently removed. They were
restored after the ID changes.

### 7.3 Move the zero-ID school and dependent references

The school with ID `0` was temporarily moved to the unused ID `2`. The
corresponding `school_id` references in dependent tables were also
temporarily changed from `0` to `2`.

Conceptually, the parent update was:

``` sql
UPDATE schools
SET id = @school_tmp
WHERE id = 0;
```

The child-reference updates followed the same pattern, for example:

``` sql
UPDATE academic_sessions
SET school_id = @school_tmp
WHERE school_id = 0;

UPDATE classes
SET school_id = @school_tmp
WHERE school_id = 0;

UPDATE subjects
SET school_id = @school_tmp
WHERE school_id = 0;
```

The same treatment was applied to the other dependent tables identified
in the dependency list: `coupons`, `notifications`,
`section_mark_schemes`, `students`, `teachers`, and `users`.

The temporary change kept the references aligned with the temporary
school ID while the foreign keys were absent.

### 7.4 Move the zero-ID subject and dependent references

The subject with ID `0` was temporarily moved to ID `34`. Its child
references were updated to match:

``` sql
UPDATE subjects
SET id = @subject_tmp
WHERE id = 0;

UPDATE scores
SET subject_id = @subject_tmp
WHERE subject_id = 0;

UPDATE subject_allocations
SET subject_id = @subject_tmp
WHERE subject_id = 0;
```

### 7.5 Move the zero-ID allocation

The allocation record with ID `0` was temporarily moved to ID `102`:

``` sql
UPDATE subject_allocations
SET id = @allocation_tmp
WHERE id = 0;
```

Its teacher, subject, and class relationships were not intended to
change.

### 7.6 Add `AUTO_INCREMENT` to all seven columns

The following alterations were applied to production:

``` sql
ALTER TABLE coupon_activations
    MODIFY COLUMN id INT NOT NULL AUTO_INCREMENT;

ALTER TABLE coupons
    MODIFY COLUMN id INT NOT NULL AUTO_INCREMENT;

ALTER TABLE schools
    MODIFY COLUMN id INT NOT NULL AUTO_INCREMENT;

ALTER TABLE scores
    MODIFY COLUMN id INT NOT NULL AUTO_INCREMENT;

ALTER TABLE section_mark_schemes
    MODIFY COLUMN id INT NOT NULL AUTO_INCREMENT;

ALTER TABLE subject_allocations
    MODIFY COLUMN id INT NOT NULL AUTO_INCREMENT;

ALTER TABLE subjects
    MODIFY COLUMN id INT NOT NULL AUTO_INCREMENT;
```

The column definitions were changed from ordinary integer primary keys
to integer primary keys with automatic ID generation.

### 7.7 Restore the original zero IDs and references

After the column alterations, the original IDs and their dependent
references were restored.

The operation conceptually reversed the temporary moves:

``` sql
UPDATE schools
SET id = 0
WHERE id = @school_tmp;
```

The corresponding child `school_id` values were returned from
`@school_tmp` to `0`.

Similarly, the subject was returned from `@subject_tmp` to ID `0`, and
`scores.subject_id` and `subject_allocations.subject_id` were returned
to `0`.

The allocation row was returned from `@allocation_tmp` to ID `0`.

The session mode `NO_AUTO_VALUE_ON_ZERO` ensured the explicit zero
values were treated as zero during these restoration operations.

### 7.8 Restore the foreign keys

The 12 constraints were added back after the parent and child IDs had
been restored.

The successfully reported restored constraints included:

-   `section_mark_schemes_ibfk_1`
-   `students_ibfk_2`
-   `subjects_ibfk_1`
-   `teachers_ibfk_2`
-   `users_ibfk_1`
-   `scores_ibfk_2`
-   `subject_allocations_ibfk_2`

The final metadata query subsequently confirmed all 12 targeted
constraints were present, including the five not individually listed in
that progress report.

The foreign-key metadata query is shown in Section 8.

### 7.9 Restore the original session SQL mode

The session mode was returned to its original value:

``` sql
SET SESSION sql_mode = 'NO_ENGINE_SUBSTITUTION';
```

The command completed successfully.

------------------------------------------------------------------------

## 8. Post-repair verification

The repair was not considered complete merely because the `ALTER TABLE`
statements succeeded. The resulting schema and relationships were
checked.

### 8.1 Verify that no integer primary key is missing `AUTO_INCREMENT`

The same metadata query used during investigation was run again:

``` sql
SELECT
    TABLE_NAME,
    COLUMN_NAME,
    EXTRA
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND COLUMN_KEY = 'PRI'
  AND DATA_TYPE IN ('int', 'bigint', 'smallint', 'mediumint')
  AND EXTRA NOT LIKE '%auto_increment%'
ORDER BY TABLE_NAME;
```

**Final result:**

``` text
Empty set
```

This is the central schema verification result. It means the query found
no integer primary-key column in the selected data types that was
missing `AUTO_INCREMENT`.

### 8.2 Verify preservation of the three zero IDs

These checks were run:

``` sql
SELECT id FROM schools WHERE id = 0;
SELECT id FROM subjects WHERE id = 0;
SELECT id FROM subject_allocations WHERE id = 0;
```

Each query returned one row containing:

``` text
0
```

Therefore, all three original zero-ID records were preserved.

### 8.3 Verify foreign-key relationships

The following query was run after the restoration:

``` sql
SELECT
    TABLE_NAME,
    CONSTRAINT_NAME,
    REFERENCED_TABLE_NAME
FROM information_schema.KEY_COLUMN_USAGE
WHERE CONSTRAINT_SCHEMA = DATABASE()
  AND REFERENCED_TABLE_NAME IS NOT NULL
ORDER BY TABLE_NAME;
```

**Final result:** 29 rows.

The output included all 12 constraints temporarily removed for the
repair:

  Child table              Constraint                      Referenced table
  ------------------------ ------------------------------- ------------------
  `academic_sessions`      `academic_sessions_ibfk_1`      `schools`
  `classes`                `classes_ibfk_1`                `schools`
  `coupon_activations`     `coupon_activations_ibfk_3`     `coupons`
  `coupons`                `coupons_ibfk_1`                `schools`
  `notifications`          `notifications_ibfk_2`          `schools`
  `section_mark_schemes`   `section_mark_schemes_ibfk_1`   `schools`
  `students`               `students_ibfk_2`               `schools`
  `subjects`               `subjects_ibfk_1`               `schools`
  `teachers`               `teachers_ibfk_2`               `schools`
  `users`                  `users_ibfk_1`                  `schools`
  `scores`                 `scores_ibfk_2`                 `subjects`
  `subject_allocations`    `subject_allocations_ibfk_2`    `subjects`

The same output also showed the other existing relationships, including
relationships from classes to teachers, coupon activations to students
and terms, scores to students/terms/academic sessions, subject
allocations to teachers and classes, and terms to academic sessions.

This confirmed that the foreign-key constraints were present in the
final schema.

### 8.4 Application-level verification

After the database repair, the user tested the previously affected
application operations and reported:

> All the affected operations work perfectly without any hurdle.

This is an application-level smoke-test confirmation from the user. It
confirms that the operations tested after the repair were functioning
normally at that time.

It does not guarantee that no future database or application issue can
occur. Continued monitoring and schema checks remain sensible.

------------------------------------------------------------------------

## 9. Related issues handled during the same incident window

This section records related work from the same production
troubleshooting period. These were separate issues and should not be
confused with the seven-table `AUTO_INCREMENT` repair.

### 9.1 Earlier `notifications.id` repair

The notifications table had previously been repaired so its `id` column
could generate IDs automatically. After that earlier repair,
notification creation was tested:

-   POST returned a redirect response (`302`).
-   The subsequent GET returned `200`.

The later seven-table audit did not list `notifications` as missing
`AUTO_INCREMENT`, which is consistent with that earlier repair having
already addressed it.

### 9.2 Earlier `classes.id` repair

The classes table had also been repaired earlier. Its ID `0` record was
moved to ID `13` because ID `1` was already occupied and ID `13` was
unused. The user confirmed there were no child references to the old
class ID `0` during that specific operation. A backup was created:

``` text
/home/CyberDodoo/classes_fix_backup.sql
```

The full backup from 4 December was also present:

``` text
/home/CyberDodoo/grpms_production_backup_2026-12-04.sql
```

This classes-table repair is distinct from the later school, subject,
and subject-allocation zero-ID preservation work.

### 9.3 Academic session and term activation bug involving ID zero

A separate application bug was identified in `app/routes/superadmin.py`.

The route used truthiness checks similar to:

``` python
if session_id:
    ...
```

and:

``` python
if term_id:
    ...
```

In Python, integer `0` is false. Therefore, a valid database record
whose ID was `0` could be skipped by these checks.

The checks were changed to explicit `None` comparisons:

``` python
if session_id is not None:
    ...
```

and:

``` python
if term_id is not None:
    ...
```

The change was committed as:

``` text
70ff076 fix: allow activation of zero-ID academic sessions and terms
```

The change was deployed, and the user confirmed that activation worked
afterward.

This was an application logic correction, not a database
`AUTO_INCREMENT` change.

------------------------------------------------------------------------

## 10. Important business-rule and data-preservation notes

### 10.1 Subject allocation uniqueness rule was not changed

The GRPMS allocation rule remains:

-   A teacher may teach many subjects.
-   A teacher may teach across many classes.
-   The same teacher may teach the same subject in multiple classes.
-   The same subject in the same class must not be allocated to two
    different teachers.

The existing uniqueness constraint is:

``` python
UniqueConstraint(
    'subject_id',
    'class_id',
    name='uq_subject_class'
)
```

This repair did not alter that rule or the constraint.

### 10.2 Preserve the meaning of existing zero IDs

The existence of an ID `0` does not automatically mean that the row is
invalid. In this production database, the three zero-ID records were
deliberately preserved.

Do not casually renumber or delete them in future work. Before changing
any primary key, inspect all dependent foreign keys and child records.

### 10.3 Do not assume local and production schemas are identical

The incident demonstrated that two databases can report the same Alembic
revision while their actual table definitions differ.

For future releases, consider adding a schema audit to the deployment
checklist. At minimum, compare important table definitions or run
targeted metadata checks against both environments.

------------------------------------------------------------------------

## 11. Future prevention and monitoring

The repair resolved the current issue, but preventing recurrence
requires a repeatable deployment and database-maintenance discipline.

### 11.1 Run a primary-key schema audit

The following query can be used periodically in production and
development:

``` sql
SELECT
    TABLE_NAME,
    COLUMN_NAME,
    COLUMN_TYPE,
    COLUMN_KEY,
    EXTRA
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND COLUMN_KEY = 'PRI'
  AND DATA_TYPE IN ('int', 'bigint', 'smallint', 'mediumint')
  AND EXTRA NOT LIKE '%auto_increment%'
ORDER BY TABLE_NAME;
```

Expected result for the current GRPMS schema:

``` text
Empty set
```

If this query returns rows, investigate them before making changes. Do
not automatically alter every returned column without checking its model
definition, data, foreign keys, and intended ID-generation strategy.

### 11.2 Inspect a table before and after schema changes

Use:

``` sql
SHOW CREATE TABLE subjects\G
```

Replace `subjects` with the table being inspected.

For a repaired ID column, the definition should contain:

``` sql
`id` int NOT NULL AUTO_INCREMENT
```

The exact integer display width and other table options may differ
between MySQL and MariaDB versions.

### 11.3 Check foreign keys after structural changes

Use:

``` sql
SELECT
    TABLE_NAME,
    CONSTRAINT_NAME,
    COLUMN_NAME,
    REFERENCED_TABLE_NAME,
    REFERENCED_COLUMN_NAME
FROM information_schema.KEY_COLUMN_USAGE
WHERE CONSTRAINT_SCHEMA = DATABASE()
  AND REFERENCED_TABLE_NAME IS NOT NULL
ORDER BY TABLE_NAME, CONSTRAINT_NAME;
```

Compare the result with the expected relationships for the current
application schema.

### 11.4 Back up before production DDL

Before any production schema repair:

1.  Confirm the database and environment.
2.  Create a fresh backup.
3.  Check that the backup file exists and has a plausible size.
4.  Record the exact commands and their outputs.
5.  Identify all foreign-key dependencies.
6.  Plan how IDs and references will be preserved.
7.  Execute one controlled stage at a time.
8.  Verify the result before proceeding.

Remember that MySQL DDL statements such as `ALTER TABLE` are not
generally rolled back as part of an ordinary transaction. A failed or
partially completed DDL sequence must be inspected carefully before
continuing.

### 11.5 Treat production schema changes as controlled operations

Avoid ad hoc production changes without recording them. If a schema
correction is intended to become part of the normal application
lifecycle, evaluate whether it should be represented by a reviewed
Alembic migration and tested on a copy of production data first.

This particular repair was performed directly in production and no new
migration was created. That fact should remain explicit in the project
history.

------------------------------------------------------------------------

## 12. Suggested future deployment checklist

Use this as a compact checklist when deploying GRPMS updates:

-   [ ] Confirm the target branch and commit.
-   [ ] Confirm the production checkout path.
-   [ ] Confirm the production database name.
-   [ ] Create a backup before any production DDL.
-   [ ] Check Alembic revision.
-   [ ] Review pending migrations before applying them.
-   [ ] Run the integer-primary-key `AUTO_INCREMENT` audit when
    investigating ID-generation issues.
-   [ ] Check foreign-key relationships before changing referenced keys.
-   [ ] Test affected create/update workflows after deployment.
-   [ ] Review PythonAnywhere error logs if a workflow fails.
-   [ ] Record the deployment commit and test outcome in
    `docs/changelog/`.

------------------------------------------------------------------------

## 13. Useful command and query reference

### Connect to production MySQL

``` bash
mysql -h CyberDodoo.mysql.pythonanywhere-services.com \
  -u CyberDodoo -p 'CyberDodoo$grpms'
```

### Check current database

``` sql
SELECT DATABASE();
```

### Check migration revision

``` sql
SELECT version_num FROM alembic_version;
```

### Inspect a table definition

``` sql
SHOW CREATE TABLE subjects\G
```

### Find integer primary keys missing `AUTO_INCREMENT`

``` sql
SELECT
    TABLE_NAME,
    COLUMN_NAME,
    EXTRA
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND COLUMN_KEY = 'PRI'
  AND DATA_TYPE IN ('int', 'bigint', 'smallint', 'mediumint')
  AND EXTRA NOT LIKE '%auto_increment%'
ORDER BY TABLE_NAME;
```

### List foreign keys

``` sql
SELECT
    TABLE_NAME,
    CONSTRAINT_NAME,
    COLUMN_NAME,
    REFERENCED_TABLE_NAME,
    REFERENCED_COLUMN_NAME
FROM information_schema.KEY_COLUMN_USAGE
WHERE CONSTRAINT_SCHEMA = DATABASE()
  AND REFERENCED_TABLE_NAME IS NOT NULL
ORDER BY TABLE_NAME, CONSTRAINT_NAME;
```

### Find the next unused ID for a table

``` sql
SELECT MAX(id) + 1 AS next_available_id
FROM subjects;
```

Use this only for inspection/planning. Do not assume the result remains
available if other users or processes can insert records concurrently.

### Check the local Git state

``` bash
cd ~/grpms.live
git status
git log -1 --oneline
```

### Pull the latest main branch in production

``` bash
cd /home/CyberDodoo/grpms_v2
git pull --ff-only origin main
```

------------------------------------------------------------------------

## 14. Final outcome

The production database repair achieved the following:

  -----------------------------------------------------------------------
  Verification item                   Outcome
  ----------------------------------- -----------------------------------
  Seven identified integer primary    Completed
  keys given `AUTO_INCREMENT`         

  Integer primary-key audit           Empty set; no missing
                                      `AUTO_INCREMENT` found

  Original `schools.id = 0` record    Preserved

  Original `subjects.id = 0` record   Preserved

  Original                            Preserved
  `subject_allocations.id = 0` record 

  Twelve temporarily removed foreign  All present in final verification
  keys                                

  Total foreign-key relationships in  29
  final listing                       

  Session SQL mode                    Restored to original session value

  Previously affected application     User reports they work normally
  operations                          

  New Alembic migration created for   No
  this repair                         
  -----------------------------------------------------------------------

**Conclusion:** The production primary-key auto-generation issue
investigated during 4--5 December 2026 was repaired and verified.
Existing zero-ID records were preserved, foreign-key relationships were
restored, and the user confirmed that the affected GRPMS operations were
functioning normally after the repair.

This record should be retained in the GRPMS repository under
`docs/changelog/` so future maintenance and deployment work can refer to
the symptoms, investigation, exact checks, repair strategy, and
verification evidence.
