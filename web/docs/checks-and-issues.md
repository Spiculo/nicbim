---
description: Validate the IFC model, check IDS requirements, find clashes, run checks before saving a version, and manage BCF issues.
section: Coordinate
order: 420
---

# Checks and issues

## Run checks

Choose *Model › Analysis and checking › Check model…*, tick the checks and press *Run checks*. Click a
result to select its elements.

| Check | What it finds |
|---|---|
| Schema validation | Errors against the IFC schema. *EXPRESS rules* adds the schema's rules and is slower |
| IDS | Elements that do not meet the information requirements in your IDS files |
| Clash detection | Elements that intersect, or that are closer than a distance |
| Rules | Elements that do not meet the rules of your project |
| Model checks | Duplicates, rooms without a name or number, walls with no length, elements without a level, doors and windows without a host, and MEP network problems |

### IDS

*Add…* copies an `.ids` file into the project. *Link…* keeps only its path. *Report…* saves the last
results as HTML or JSON.

### Clash sets

A clash set compares two groups. Each group is a list of IFC classes, a saved
[Find & Select](navigation-and-selection.md#find--select) criteria set or a selection set. Leave the
second group empty to check the first one against itself.

- **Hard clash**: the elements intersect by more than the tolerance.
- **Clearance**: the elements are closer than the distance.

### Rules

NicBim has no building code in it. You add the limits of your project in the *Rules* tab of the *Checks* panel.

- A rule says what elements must have. For example, rooms whose name contains "Bedroom" must have an area of at
  least 9 m².
- *How many* says how many elements must have it: all of them, or at least, at most or exactly a number. The number is
  for the building, for each level or for each [dwelling](rooms-and-areas.md#dwellings). For example, at least one room
  of 10 m² in each dwelling. A project without dwellings is one dwelling.
- A rule is an error or a warning. It can name the article it comes from.
- *File* takes the rules to another project.
- An AI agent can read a regulation and propose its rules. Approve each one before NicBim uses it.

*Check while drawing* checks the elements that you change. The status bar shows the number of issues. Click it
for the list.

## Before you save a version

For each check, choose *Off*, *Warn and save* or *Block the save*. The results are stored with the
version. *Checks…* in the *History* panel shows them.

## Issues

*Model › Analysis and checking › Issues…* manages the issues of the project.

- An issue has a title, description, status, priority, assignee and comments.
- *Show viewpoint* restores the camera and the selection.
- *Send to issues* in the *Checks* panel makes an issue from each result.
- *Import BCF…* and *Export BCF…* exchange issues with other programs.

## Energy and daylight

*Model › Analysis and checking › Energy and daylight…* estimates heating, lighting and daylight from the
model. Use it to compare options. It is not a compliance calculation.
